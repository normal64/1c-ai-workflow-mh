import argparse
import contextlib
import difflib
import io
import re
import sys
import unicodedata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from parser_1c import (
    PROC_END_RE,
    PROC_START_RE,
    META_TYPE_MAP,
    _get_all_bsl_files,
    _read_clean_lines,
    bind_call,
    call_args_at,
    deleted_procedure_names,
    extract_affected_procedures,
    find_local_callers,
    find_metadata_handlers,
    find_reverse_dependencies,
    format_dcs,
    format_passport,
    format_role_rights,
    list_procedures,
    object_passport,
    parse_dcs,
    parse_diff,
    parse_object_metadata,
    parse_signature,
    read_text_auto,
    role_rights,
    split_lines,
)

CONFIG_DIR = BASE_DIR / "config-dump"
DIFF_TXT = BASE_DIR / "input" / "diff.txt"
DIFF_GIT = BASE_DIR / "input" / "config.diff"
TZ_MD = BASE_DIR / "input" / "tz.md"
PLAN_MD = BASE_DIR / "TEST_PLAN.md"
CLARIFICATIONS_MD = BASE_DIR / "input" / "clarifications.md"
CONTEXT_MD = BASE_DIR / "context.md"

NEW_MODULE_PREFIXES = ("МодульВнеПроцедур", "НовыйМодуль")
DEFAULT_MAX_CODE_LINES = 400


# --------------------------------------------------------------------------- общие утилиты

def _get_diff_file() -> Path:
    if DIFF_TXT.exists() and DIFF_TXT.stat().st_size > 0:
        return DIFF_TXT
    if DIFF_GIT.exists() and DIFF_GIT.stat().st_size > 0:
        return DIFF_GIT
    print("ERROR: Не найден файл сравнения input/diff.txt или input/config.diff.")
    raise SystemExit(1)


def _normalize_bsl_rel(raw_path: str) -> str:
    clean = raw_path.strip().replace("\\", "/")
    clean = re.sub(r"^(\./)?config-dump/", "", clean)
    return clean


def _require_module(rel_path: str) -> Path:
    full_path = CONFIG_DIR / rel_path
    if not full_path.exists():
        print(f"ERROR: Файл не найден: config-dump/{rel_path}")
        raise SystemExit(1)
    return full_path


def _is_git_diff(diff_file: Path) -> bool:
    return any(ln.startswith("+++ ") for ln in split_lines(read_text_auto(diff_file))[:50])


# --------------------------------------------------------------------------- метаданные

def _print_meta(rel_path: str, meta: dict | None = None, find: str | None = None, show_all: bool = False) -> dict:
    if meta is None:
        meta = parse_object_metadata(rel_path, CONFIG_DIR)

    print(f"# Метаданные и UI: `{rel_path}`")
    print(f"**Синоним объекта:** {meta['synonym'] or 'Не определён'}")
    print(f"**Движения по регистрам:** {', '.join(meta['registers']) if meta['registers'] else 'Нет'}\n")

    print("## 1. Обязательные реквизиты (FillChecking = ShowError)")
    print("\n".join(f"- {r}" for r in meta["required_fields"]) or "- Нет")

    total_v = meta.get("validation_total", len(meta["validation_checks"]))
    shown_v = len(meta["validation_checks"])
    suffix_v = f" (показано {shown_v} из {total_v})" if total_v > shown_v else ""
    print(f"\n## 2. Проверки и отказы в процедурах записи/проведения/заполнения модуля объекта{suffix_v}")
    print("\n".join(f"- {c}" for c in meta["validation_checks"]) or "- Не найдены")

    all_el = meta.get("form_elements_all") or meta["form_elements"]
    if find:
        needle = find.lower()
        elements = [e for e in all_el if needle in e.lower()]
        suffix_el = f" (отбор по «{find}»: {len(elements)} из {len(all_el)})"
    elif show_all:
        elements = all_el
        suffix_el = f" (все {len(all_el)})"
    else:
        elements = meta["form_elements"]
        suffix_el = f" (показано {len(elements)} из {len(all_el)}; полный список: `meta <путь> --all`, поиск: `--find`)" if len(all_el) > len(elements) else ""
    print(f"\n## 3. Элементы формы (русские заголовки для инструкций){suffix_el}")
    empty_msg = "- Совпадений нет" if find else "- Формы не найдены"
    print("\n".join(f"- {e}" for e in elements) or empty_msg)
    return meta


def _fmt_binding(bindings: dict, name: str) -> str:
    sources = list(dict.fromkeys(bindings.get(name.lower(), [])))
    return f" ← {'; '.join(sources)}" if sources else ""


# --------------------------------------------------------------------------- привязка аргументов вызовов

_REF_RE = re.compile(r"^`([^`]+?):(\d+)`")


def _binding_lines(proc_name: str, sig_module: Path, refs: list[str], local_module: Path | None = None, limit: int = 8) -> list[str]:
    """Для каждого вызова показывает, какое значение получил каждый параметр (с учётом пропусков и значений по умолчанию)."""
    sig_lines = _read_clean_lines(sig_module)
    params = parse_signature(sig_lines, proc_name)
    if params is None:
        return []
    out = [f"Сигнатура `{proc_name}({', '.join(('Знач ' if p['by_val'] else '') + p['name'] + (' = ' + p['default'] if p['default'] is not None else '') for p in params)})`. "
           "Пропущенный аргумент получает значение по умолчанию из сигнатуры (если его нет — Неопределено):"]
    shown = 0
    for r in refs:
        m = _REF_RE.match(r)
        if not m or shown >= limit:
            continue
        loc, ln = m.group(1), int(m.group(2))
        path = (CONFIG_DIR / loc) if "/" in loc else local_module
        if path is None or not path.exists():
            continue
        args = call_args_at(_read_clean_lines(path), ln, proc_name)
        if args is None:
            continue
        bound, warns = bind_call(params, args)
        out.append(f"- `{loc}:{ln}` → " + "; ".join(bound) + (f" [ВНИМАНИЕ: {'; '.join(warns)}]" if warns else ""))
        shown += 1
    return out if shown else []


# --------------------------------------------------------------------------- inspect / diff-code

def _print_callers_section(rel_path: str, full_path: Path, procs: list, old_blocks: list, bindings: dict) -> None:
    print("\n## 4. Точки вызова изменённых процедур (регресс)")
    real = [p for p in procs if not p["name"].startswith(NEW_MODULE_PREFIXES)]
    new_module = any(p.get("new_module") for p in procs)
    exports = [p for p in real if p["is_export"]]
    privates = [p for p in real if not p["is_export"]]

    if new_module:
        print("- Модуль новый: прежних вызовов нет. Точки входа смотрите в оглавлении модуля ниже "
              "(привязки `←` к элементам формы, экспортные процедуры — к вызовам из регламентных заданий и других модулей).")
        exp_names = [t["name"] for t in next(p for p in procs if p.get("new_module")).get("toc", []) if t["is_export"]]
        handlers = find_metadata_handlers(rel_path, exp_names, CONFIG_DIR)
        for h in handlers:
            print(f"- {h}")
        if exp_names:
            nrefs, nstatus = find_reverse_dependencies(
                [{"name": n, "is_export": True} for n in exp_names], full_path, CONFIG_DIR, limit=40
            )
            if nrefs:
                print(f"- Вызовы экспортных процедур нового модуля из других модулей ({len(nrefs)}{'+' if nstatus == 'truncated' else ''}):")
                print("\n".join(f"  - {r}" for r in nrefs))
                for n in exp_names:
                    nb = _binding_lines(n, full_path, [r for r in nrefs if f"{n}(" in r])
                    if nb:
                        print(f"- Привязка аргументов вызовов `{n}`:")
                        print("\n".join(f"  {b}" for b in nb))
    if exports:
        names = [p["name"] for p in exports]
        refs, status = find_reverse_dependencies(exports, full_path, CONFIG_DIR, limit=25)
        handlers = find_metadata_handlers(rel_path, names, CONFIG_DIR)
        print(f"- Экспортные процедуры: {', '.join(f'`{n}`' for n in names)}")
        for h in handlers:
            print(f"- {h}")
        if refs:
            print("\n".join(f"- {r}" for r in refs))
        if status == "truncated":
            print("- ... [вывод обрезан по лимиту 25 вызовов; полный поиск: `callers <путь> <Имя> --limit 100`]")
        elif not refs and not handlers:
            print("- В других модулях и в регламентных заданиях/подписках вызовов не найдено (проверьте динамические вызовы `Выполнить`/`ВызватьСервер`)")
        elif not refs:
            print("- Вызовов из кода других модулей не найдено (процедуры вызываются только из метаданных выше)")
    for p in exports:
        blines = _binding_lines(p["name"], full_path, [r for r in refs if f"{p['name']}(" in r]) if exports else []
        if blines:
            print(f"- Привязка аргументов вызовов `{p['name']}`:")
            print("\n".join(f"  {b}" for b in blines))
    if privates:
        names = [p["name"] for p in privates]
        refs, status = find_local_callers(full_path, names)
        print(f"- Неэкспортные процедуры (вызовы из других модулей невозможны): {', '.join(f'`{n}`' for n in names)}")
        ui = [f"`{p['name']}`{_fmt_binding(bindings, p['name'])}" for p in privates if bindings.get(p["name"].lower())]
        for u in ui:
            print(f"- Вызывается из интерфейса: {u}")
        if refs:
            print("- Локальные вызовы внутри этого модуля:")
            print("\n".join(f"  - {r}" for r in refs))
        elif not ui:
            print("- Ни локальных вызовов, ни привязок к элементам формы не найдено (возможна привязка в другом модуле или динамическая)")
    if not real and not new_module:
        print("- Изменены только фрагменты вне процедур: вызовы не применимы")

    # Удалённые процедуры: остались ли вызовы
    if old_blocks:
        present = {t["name"].lower() for t in list_procedures(_read_clean_lines(full_path))}
        gone = [n for n in deleted_procedure_names(old_blocks) if n.lower() not in present]
        if gone:
            refs, status = find_reverse_dependencies(
                [{"name": n, "is_export": True} for n in gone], full_path, CONFIG_DIR, limit=25, include_self=True
            )
            handlers = find_metadata_handlers(rel_path, gone, CONFIG_DIR)
            print(f"\n### Удалённые процедуры: {', '.join(f'`{n}`' for n in gone)}")
            if refs or handlers:
                print("- ВНИМАНИЕ: на удалённые процедуры остались ссылки (будет ошибка выполнения):")
                for h in handlers:
                    print(f"  - {h}")
                for r in refs:
                    print(f"  - {r}")
            else:
                print("- Ссылок на удалённые процедуры в коде и метаданных не найдено")


def _print_new_module_toc(p: dict, bindings: dict) -> None:
    toc = p.get("toc", [])
    if not toc:
        return
    print("### Оглавление нового модуля")
    for t in toc[:80]:
        mark = "экспорт" if t["is_export"] else "локальная"
        directive = f" {t['directive']}" if t.get("directive") else ""
        print(f"- `{t['name']}` [{mark}]{directive}{_fmt_binding(bindings, t['name'])} (строки {t['start']}–{t['end']})")
    if len(toc) > 80:
        print(f"- ... [показано 80 из {len(toc)} процедур]")
    print()


def _print_diff_and_callers(
    rel_path: str, include_callers: bool = False, meta: dict | None = None,
    max_lines: int = DEFAULT_MAX_CODE_LINES, preview_limit: int = 250,
) -> None:
    full_path = _require_module(rel_path)

    if meta is None:
        meta = parse_object_metadata(rel_path, CONFIG_DIR)

    diff_file = _get_diff_file()
    diff_data, _, deleted_snippets = parse_diff(diff_file, CONFIG_DIR)
    changed_lines = diff_data.get(rel_path)
    old_blocks = deleted_snippets.get(rel_path, [])

    if not changed_lines and not old_blocks:
        print(f"\nINFO: В файле `{rel_path}` нет зафиксированных изменений в diff.")
        return

    procs = extract_affected_procedures(full_path, changed_lines or [], preview_limit=preview_limit)
    bindings = meta.get("proc_ui_bindings", {})

    if include_callers:
        _print_callers_section(rel_path, full_path, procs, old_blocks, bindings)

    if old_blocks:
        print(f"\n# Удалённый / заменённый код (Было, строки — в прежней версии): `{rel_path}`\n```bsl")
        joined_old = "\n---\n".join(old_blocks)
        old_lines = joined_old.splitlines()
        if len(old_lines) > 120:
            print("\n".join(old_lines[:120]))
            print(f"... [обрезано, всего {len(old_lines)} строк; полный фрагмент: `diff-raw \"<имя процедуры>\"`]")
        else:
            print(joined_old)
        print("```")

    print(f"\n# Актуальный код изменённых процедур (Стало, строки с `>` изменены): `{rel_path}`\n")
    budget = max_lines
    omitted = []
    for p in procs:
        if p.get("new_module"):
            _print_new_module_toc(p, bindings)
        header = f"## `{p['name']}`{_fmt_binding(bindings, p['name'])} (строки {p['start']}–{p['end']})"
        code_lines = p["code"].split("\n")
        if budget <= 0:
            omitted.append(f"`{p['name']}` (строки {p['start']}–{p['end']})")
            continue
        print(header)
        if len(code_lines) > budget:
            print("```bsl\n" + "\n".join(code_lines[:budget]) + "\n```")
            print(f"... [усечено: показано {budget} из {len(code_lines)} строк; остальное: `read-proc <путь> <Имя>`]\n")
            budget = 0
        else:
            print(f"```bsl\n{p['code']}\n```\n")
            budget -= len(code_lines)
    if omitted:
        print(f"... [лимит {max_lines} строк кода исчерпан; не показаны: {', '.join(omitted)}. "
              f"Используйте `read-proc <путь> <Имя>` или `--max-lines`]")


# --------------------------------------------------------------------------- summary

def _compact_meta(meta_changes: list[str]) -> list[str]:
    """Группирует «Новый объект метаданных: `Роль.X`» по типам; редкие остаются отдельными строками."""
    group_re = re.compile(r"^Новый объект метаданных: `([^.`]+)\.(.+)`$")
    groups: dict[str, list[str]] = {}
    rest: list[tuple[int, str]] = []
    first_pos: dict[str, int] = {}
    for i, mc in enumerate(meta_changes):
        m = group_re.match(mc)
        if m:
            groups.setdefault(m.group(1), []).append(m.group(2))
            first_pos.setdefault(m.group(1), i)
        else:
            rest.append((i, mc))
    out = list(rest)
    for typ, names in groups.items():
        pos = first_pos[typ]
        if len(names) >= 3:
            out.append((pos, f"Новые объекты «{typ}» ({len(names)}): " + ", ".join(f"`{n}`" for n in names)))
        else:
            out.extend((pos, f"Новый объект метаданных: `{typ}.{n}`") for n in names)
    out.sort(key=lambda x: x[0])
    return [t for _, t in out]


def cmd_summary(_args: argparse.Namespace) -> None:
    diff_file = _get_diff_file()
    diff_data, meta_changes, deleted_snippets = parse_diff(diff_file, CONFIG_DIR)

    deleted_only = [p for p in deleted_snippets if p not in diff_data]
    if not diff_data and not meta_changes and not deleted_only:
        print("ERROR: Изменения не найдены. Проверьте diff и config-dump/.")
        raise SystemExit(1)

    rel_diff = diff_file.relative_to(BASE_DIR).as_posix()
    print(f"# Сводка изменений конфигурации (источник: `{rel_diff}`)\n")
    if _is_git_diff(diff_file):
        print("> ВНИМАНИЕ: git-формат diff — изменения метаданных, форм и ролей не анализируются, "
              "в сводке только .bsl-модули.\n")

    print("## Изменённые модули (.bsl)")
    for rel_path, changed_lines in diff_data.items():
        full_path = CONFIG_DIR / rel_path
        procs = extract_affected_procedures(full_path, changed_lines)
        meta = parse_object_metadata(rel_path, CONFIG_DIR, light=True)
        syn = meta["synonym"] or "Модуль"
        if procs and procs[0].get("new_module"):
            toc = procs[0].get("toc", [])
            exp = sum(1 for t in toc if t["is_export"])
            desc = f"новый модуль, {procs[0]['name'].split('всего ')[-1].rstrip(')')}; процедур: {len(toc)} (экспортных: {exp})"
        else:
            names = [f"`{p['name']}`" for p in procs]
            shown = ", ".join(names[:12]) + (f" … (ещё {len(names) - 12})" if len(names) > 12 else "")
            desc = f"затронуты процедуры: {shown or 'нет'}"
        print(f"- **{rel_path}** ({syn}) — {desc}")
    for rel_path in deleted_only:
        names = deleted_procedure_names(deleted_snippets[rel_path])
        what = f"удалены процедуры: {', '.join(f'`{n}`' for n in names)}" if names else "удалены строки кода"
        print(f"- **{rel_path}** — только удаление кода, {what}; детали: `inspect {rel_path}`")

    no_code = _reports_without_code(meta_changes)
    if no_code:
        print("\n## Объекты без кода")
        for n in no_code:
            print(f"- Отчёт `{n}`: модулей нет, логика — в схеме компоновки данных; смотрите `passport Отчет.{n}` (в `bundle` включено автоматически)")

    if meta_changes:
        compact = _compact_meta(meta_changes)
        print("\n## Изменения метаданных, форм и ролей")
        for mc in compact[:30]:
            if len(mc) > 260:
                mc = mc[:257] + "... [обрезано; подробности через diff-raw]"
            print(f"- {mc}")
        if len(compact) > 30:
            print(f"- ... [показано 30 из {len(compact)} записей; остальное: `diff-raw \"<имя объекта>\"`]")


def cmd_inspect(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    meta = _print_meta(rel_path)
    _print_diff_and_callers(rel_path, include_callers=True, meta=meta, max_lines=args.max_lines)


def cmd_diff_code(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    _print_diff_and_callers(rel_path, include_callers=False, max_lines=args.max_lines)


def cmd_meta(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    _print_meta(rel_path, find=args.find, show_all=args.all)


def cmd_procs(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    full_path = _require_module(rel_path)
    meta = parse_object_metadata(rel_path, CONFIG_DIR)
    bindings = meta.get("proc_ui_bindings", {})
    toc = list_procedures(_read_clean_lines(full_path))
    print(f"# Оглавление модуля `{rel_path}` (процедур: {len(toc)})")
    for t in toc:
        mark = "экспорт" if t["is_export"] else "локальная"
        directive = f" {t['directive']}" if t.get("directive") else ""
        print(f"- `{t['name']}` [{mark}]{directive}{_fmt_binding(bindings, t['name'])} (строки {t['start']}–{t['end']})")


# --------------------------------------------------------------------------- callers / read-proc

def cmd_callers(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    full_path = _require_module(rel_path)

    procs = [{"name": args.proc, "is_export": True}]
    refs, status = find_reverse_dependencies(procs, full_path, CONFIG_DIR, limit=args.limit)
    handlers = find_metadata_handlers(rel_path, [args.proc], CONFIG_DIR)
    local, _ = find_local_callers(full_path, [args.proc], limit=args.limit)

    print(f"# Точки вызова `{args.proc}` (из `{rel_path}`)\n")
    for h in handlers:
        print(f"- {h}")
    for r in refs:
        print(f"- {r}")
    if status == "truncated":
        print(f"- ... [обрезано по лимиту {args.limit}]")
    if local:
        print("\nЛокальные вызовы внутри этого модуля:")
        print("\n".join(f"- {r}" for r in local))
    blines = _binding_lines(args.proc, full_path, refs + local, local_module=full_path)
    if blines:
        print("\n## Привязка аргументов вызовов")
        print("\n".join(blines))
    if not (handlers or refs or local):
        print("- Вызовов не найдено ни в коде, ни в регламентных заданиях/подписках")


def cmd_read_proc(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    full_path = _require_module(rel_path)

    lines = _read_clean_lines(full_path)
    target = args.proc.lower()
    in_proc = False
    proc_start = 0

    for idx, line in enumerate(lines, start=1):
        m_start = PROC_START_RE.match(line)
        if m_start and not in_proc:
            if m_start.group(2).lower() == target:
                in_proc = True
                proc_start = idx - 1 if (idx > 1 and lines[idx - 2].strip().startswith("&")) else idx
        elif PROC_END_RE.match(line) and in_proc:
            slice_lines = lines[proc_start - 1 : idx]
            if len(slice_lines) > 250:
                slice_lines = slice_lines[:250] + [f"... [обрезано, всего строк в процедуре: {idx - proc_start + 1}]"]
            formatted = "\n".join(f"  {i}: {ln}" for i, ln in enumerate(slice_lines, start=proc_start))
            print(f"# Процедура `{args.proc}` в `{rel_path}` (строки {proc_start}–{idx})\n```bsl\n{formatted}\n```")
            return

    print(f"ERROR: Процедура или функция `{args.proc}` не найдена в `{rel_path}`.")
    try:
        _, _, deleted = parse_diff(_get_diff_file(), CONFIG_DIR)
        if args.proc.lower() in [n.lower() for n in deleted_procedure_names(deleted.get(rel_path, []))]:
            print("INFO: Процедура удалена в этой доработке — её прежний текст в блоке «Было» вывода "
                  f"`inspect {rel_path}`. `read-proc` читает только актуальный дамп.")
    except SystemExit:
        pass


# --------------------------------------------------------------------------- diff-raw

_NODE_LINE_RE = re.compile(r"^([ \t]*)-[ \t]*(?:\*\*\*|-->|<--|\^)?[ \t]*(.+)$")


def _breadcrumb(lines: list[str], idx: int) -> str:
    """Путь по дереву отчёта сравнения: «Конфигурация › Объект › Форма › Модуль»."""
    def indent_of(s: str) -> int:
        return len(s) - len(s.lstrip(" \t"))

    cur = indent_of(lines[idx]) if lines[idx].strip() else 10 ** 6
    crumbs = []
    for j in range(idx - 1, -1, -1):
        m = _NODE_LINE_RE.match(lines[j])
        if m and len(m.group(1)) < cur:
            crumbs.append(m.group(2).strip())
            cur = len(m.group(1))
            if cur == 0:
                break
    crumbs = [c for c in reversed(crumbs) if not c.startswith("Конфигурация.")]
    return " › ".join(crumbs[-4:])


def cmd_diff_raw(args: argparse.Namespace) -> None:
    diff_file = _get_diff_file()
    lines = split_lines(read_text_auto(diff_file))
    query = args.query.lower()

    hits = [i for i, ln in enumerate(lines) if query in ln.lower()]
    if not hits:
        print(f"INFO: По запросу `{args.query}` в diff ничего не найдено.")
        return
    if args.skip:
        hits = hits[args.skip:]
        if not hits:
            print(f"INFO: После пропуска {args.skip} совпадений ничего не осталось.")
            return

    print(f"# Фрагменты diff по запросу `{args.query}` (совпадений: {len(hits) + args.skip}, пропущено: {args.skip})")
    print("```diff")
    shown_until = -1
    printed = 0
    for n, h in enumerate(hits):
        if h <= shown_until:
            continue
        start = max(shown_until + 1, h - 5)
        end = min(len(lines), h + args.context)
        crumb = _breadcrumb(lines, h)
        if shown_until != -1 and start > shown_until + 1:
            print("... ---")
        if crumb:
            print(f"# путь: {crumb}")
        for idx in range(start, end):
            print(f"{idx + 1}: {lines[idx]}")
            printed += 1
            if printed >= 160:
                shown_hits = n + 1
                print(f"... [вывод ограничен 160 строками; продолжить: `diff-raw \"{args.query}\" --skip {args.skip + shown_hits}`]")
                print("```")
                return
        shown_until = end - 1
    print("```")


# --------------------------------------------------------------------------- lint-plan

_SEP_RE = re.compile(r"^\s*\|[\s:\-|]+\|\s*$")
_CYR = re.compile(r"[А-Яа-яЁё]")
_LAT = re.compile(r"[A-Za-z]")
_ACCENT_LAT = re.compile(r"[A-Za-z]*[À-ÖØ-öø-ÿĀ-ž][A-Za-zÀ-ÿĀ-ž]*")
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_BAD_SCRIPTS = ("CJK", "ARABIC", "HEBREW", "GREEK", "DEVANAGARI", "THAI", "HANGUL", "HIRAGANA", "KATAKANA")


_SEP_ANY_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _is_separator(line: str) -> bool:
    return "|" in line and bool(_SEP_ANY_RE.match(line))


def _scan_tables(lines: list[str]) -> tuple[list[tuple[int, int]], list[str]]:
    """Находит таблицы Markdown, в том числе без внешних вертикальных черт (`ID | Суть` / `--- | ---`).
    Возвращает ([(строка шапки, конец_исключая)], ошибки разметки)."""
    proper: list[tuple[int, int]] = []
    problems: list[str] = []
    n, i, in_fence = len(lines), 0, False
    while i < n:
        ln = lines[i]
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue
        if "|" in ln and i + 1 < n and _is_separator(lines[i + 1]) and not _is_separator(ln):
            s, j = i, i + 2
            while j < n and lines[j].strip() and "|" in lines[j]:
                j += 1
            proper.append((s, j))
            ncols = len(_split_cells(lines[s]))
            for k in range(s + 2, j):
                got = len(_split_cells(lines[k]))
                if got != ncols:
                    problems.append(f"стр. {k + 1}: в строке таблицы {got} столбцов, в шапке {ncols}")
            m = j
            while m < n and not lines[m].strip():
                m += 1
            if (m > j and m < n and "|" in lines[m] and not lines[m].lstrip().startswith("#")
                    and not (m + 1 < n and _is_separator(lines[m + 1])) and len(_split_cells(lines[m])) == ncols):
                e = m
                while e < n and lines[e].strip() and "|" in lines[e]:
                    e += 1
                problems.append(
                    f"стр. {j + 1}–{m}: пустая строка внутри таблицы — строки с {m + 1} оторваны от шапки "
                    f"(строка {s + 1}) и не отображаются как таблица"
                )
                i = e
                continue
            i = j
            continue
        if ln.lstrip().startswith("|"):
            j = i
            while j < n and lines[j].lstrip().startswith("|"):
                j += 1
            problems.append(f"стр. {i + 1}: у таблицы нет строки-разделителя `| --- |` после шапки")
            i = j
            continue
        i += 1
    return proper, problems


_LATIN_OK = {
    "NULL", "HTTP", "HTTPS", "COM", "XML", "XDTO", "JSON", "WS", "WEB", "FTP", "SMTP", "POP3", "IMAP", "URL", "URI", "GUID",
    "UUID", "SQL", "ZIP", "DOM", "SAX", "XSLT", "XPATH", "SOAP", "TCP", "IP", "ID", "UI", "API", "ODBC", "OLE", "ODATA", "SSL",
    "TLS", "PDF", "HTML", "CSV", "XLSX", "XLS", "MXL", "DCS",
}
_EN_OK = {"xlsx", "xls", "csv", "pdf", "html", "xml", "json", "http", "https", "ftp", "url", "sql", "mxl", "bsl", "txt", "md",
          "exe", "zip", "ini", "dcs", "ole", "com", "api", "gui", "null", "true", "false"}


def _latin_parts_ok(word: str) -> bool:
    """Смесь алфавитов легальна в технических именах 1С: ЕСТЬNULL, HTTPСоединение, COMОбъект, ЧтениеJSON, ФабрикаXDTO."""
    return all(p.upper() in _LATIN_OK for p in re.findall(r"[A-Za-z]+", word))


def _split_cells(row: str) -> list[str]:
    body = row.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", body)]


STANDARD_NAMES = {
    "призаписи", "передзаписью", "послезаписи", "обработкапроведения", "обработкапроверкизаполнения",
    "обработказаполнения", "передудалением", "прикопировании", "присозданиинасервере", "приоткрытии",
    "призакрытии", "передзакрытием", "приизменении", "передзаписьюнасервере", "послезаписинасервере",
    "приполученииданныхнасервере", "обработкаудаленияпроведения", "обработкаоповещения", "обработкавыбора",
    "приустановкевременногономера", "приустановкеновогономера",
}


def _metadata_names() -> set[str]:
    """Имена объектов метаданных (папки и xml верхнего уровня дампа): справочники, регистры, роли и т.д."""
    names: set[str] = set()
    if CONFIG_DIR.exists():
        for folder in CONFIG_DIR.iterdir():
            if folder.is_dir():
                for entry in folder.iterdir():
                    names.add(entry.stem.lower())
    return names


def _plan_corpus() -> tuple[str, set[str]]:
    """Текст, в котором обязаны находиться идентификаторы из плана: diff, ТЗ, изменённые модули."""
    chunks = []
    try:
        diff_file = _get_diff_file()
        chunks.append(read_text_auto(diff_file))
        diff_data, corpus_meta, deleted = parse_diff(diff_file, CONFIG_DIR)
        for ru, nm in _new_objects(corpus_meta):
            chunks.extend(_passport_lines(ru, nm))
    except SystemExit:
        diff_data, deleted = {}, {}
    if TZ_MD.exists():
        chunks.append(read_text_auto(TZ_MD))
    for extra in (CONTEXT_MD, CLARIFICATIONS_MD):
        if extra.exists():
            chunks.append(read_text_auto(extra))
    proc_names: set[str] = set()
    for rel in list(diff_data) + list(deleted):
        p = CONFIG_DIR / rel
        chunks.append(rel)
        if p.exists():
            text = read_text_auto(p)
            chunks.append(text)
            proc_names.update(t["name"] for t in list_procedures(split_lines(text)))
            meta = parse_object_metadata(rel, CONFIG_DIR)
            chunks.extend(meta.get("form_elements_all", []))
            chunks.extend(meta.get("required_fields", []))
    return "\n".join(chunks).lower(), proc_names


def cmd_lint_plan(args: argparse.Namespace) -> None:
    path = Path(args.path) if args.path else PLAN_MD
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.exists():
        print(f"ERROR: Файл не найден: {path.name}")
        raise SystemExit(1)

    lines = split_lines(read_text_auto(path))
    text = "\n".join(lines)
    errors: list[str] = []
    warns: list[str] = []

    # --- таблицы
    proper, table_problems = _scan_tables(lines)
    errors.extend(table_problems)

    no_markup = (not any(re.match(r"^#{1,6}\s", ln) for ln in lines) and not proper and len([x for x in lines if x.strip()]) >= 30)
    if no_markup:
        errors.append("в файле нет разметки Markdown (ни заголовков `#`, ни таблиц): вероятно, текст скопирован из чата выделением. "
                      "Используйте кнопку «Копировать» у сообщения или попросите модель вернуть документ в блоке кода ````markdown")

    # --- структура и маркеры
    for pat, title in [
        (r"^#{1,6}\s*1\.(?!\d)", "раздел 1"), (r"^#{1,6}\s*1\.1\b", "1.1"), (r"^#{1,6}\s*1\.2\b", "1.2"), (r"^#{1,6}\s*1\.3\b", "1.3"),
        (r"^#{1,6}\s*2\.(?!\d)", "раздел 2"), (r"^#{1,6}\s*3\.(?!\d)", "раздел 3"),
        (r"^#{1,6}\s*4\.(?!\d)", "раздел 4"), (r"^#{1,6}\s*5\.(?!\d)", "раздел 5"),
    ]:
        if not no_markup and not re.search(pat, text, re.MULTILINE):
            errors.append(f"нет обязательного заголовка: {title}")
    if not re.search(r"^#{1,6}\s*1\.4\b", text, re.MULTILINE):
        warns.append("нет подраздела 1.4 «Матрица трассировки требований ТЗ» — без неё не видны требования без реализации в коде")
    # Маркеры считаются только когда стоят отдельной строкой: упоминание в тексте или в `код-спанах` ошибкой не является.
    def _marker_lines(pattern: str) -> list[int]:
        return [n for n, ln in enumerate(lines, start=1) if re.match(rf"^\s*<!--\s*{pattern}\s*-->\s*$", ln)]

    if _marker_lines(r"SECTION_\d+"):
        errors.append("остались маркеры-заглушки `<!-- SECTION_N -->` отдельной строкой — раздел не заполнен "
                      f"(строки {', '.join(map(str, _marker_lines(r'SECTION_\\d+')))})")
    heading_audit = [n for n, ln in enumerate(lines, start=1) if re.match(r"^#{1,6}\s*Саморевизия", ln)]
    if _marker_lines("AUDIT_SECTION") and heading_audit:
        errors.append("раздел «Саморевизия» добавлен, но маркер `<!-- AUDIT_SECTION -->` не удалён")
    if len(heading_audit) > 1:
        errors.append("раздел «Саморевизия QA-аудитора» продублирован")
    end_count = len(_marker_lines("END_OF_REPORT"))
    if end_count > 1:
        errors.append(f"маркер `<!-- END_OF_REPORT -->` встречается {end_count} раз")
    if heading_audit and end_count == 0:
        warns.append("есть «Саморевизия», но нет маркера `<!-- END_OF_REPORT -->`")
    if end_count == 1 and [ln for ln in lines if ln.strip()][-1].strip() != "<!-- END_OF_REPORT -->":
        warns.append("маркер `<!-- END_OF_REPORT -->` не последняя строка файла")

    # --- повреждённый текст (смесь алфавитов, диакритика, чужие письменности)
    in_fence = False
    english_hits: dict[str, int] = {}
    for n, ln in enumerate(lines, start=1):
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for w in _WORD_RE.findall(ln):
            if _CYR.search(w) and _LAT.search(w) and not _latin_parts_ok(w):
                errors.append(f"стр. {n}: слово `{w}` смешивает кириллицу и латиницу (повреждённый идентификатор или опечатка)")
            elif _ACCENT_LAT.fullmatch(w):
                errors.append(f"стр. {n}: слово `{w}` содержит символы с диакритикой (искажение при генерации)")
        for en in re.findall(r"(?<![\w.\-/\\])[a-z]{3,}(?![\w.\-/\\])", re.sub(r"`[^`]*`", " ", ln)):
            if en not in _EN_OK:
                english_hits.setdefault(en, n)
        for ch in ln:
            if unicodedata.name(ch, "").split(" ")[0] in _BAD_SCRIPTS:
                errors.append(f"стр. {n}: символ `{ch}` чужой письменности")
                break

    if english_hits:
        sample = ", ".join(f"`{w}` (стр. {n})" for w, n in list(english_hits.items())[:8])
        warns.append(f"английские слова вне кода — возможна утечка языка модели: {sample}")

    # --- таблица дефектов должна различать подтверждённое и гипотезы
    for (s, e) in proper:
        if re.match(r"^\|?\s*ID\s*\|", lines[s]) and "Суть проблемы" in lines[s] and "Статус" not in lines[s]:
            warns.append(f"стр. {s + 1}: в таблице дефектов нет колонки «Статус» (подтверждено кодом / гипотеза для проверки на стенде)")

    # --- идентификаторы и ссылки на дефекты
    corpus, changed_procs = _plan_corpus()
    defect_tables = [(s, e) for (s, e) in proper if "Суть проблемы" in lines[s]]
    id_re = re.compile(r"^Д-?(\d+)$")
    if defect_tables:
        defined = {f"Д{id_re.match(_split_cells(lines[k])[0]).group(1)}" for (s, e) in defect_tables
                   for k in range(s + 2, e) if id_re.match(_split_cells(lines[k])[0])}
        collide = []
        for (s, e) in proper:
            if (s, e) in defect_tables:
                continue
            collide += [_split_cells(lines[k])[0] for k in range(s + 2, e) if id_re.match(_split_cells(lines[k])[0])]
        if collide:
            warns.append("в других таблицах (не 1.2) есть идентификаторы вида `Д-N`, совпадающие по написанию с ID дефектов: "
                         + ", ".join(sorted(set(collide))[:10]) + " — переименуйте (например, `РД-N` для документов) во избежание путаницы")
        collide_nums = {f"Д{id_re.match(c).group(1)}" for c in collide}
    else:
        defined = {d.replace("-", "") for d in re.findall(r"^\|?\s*(Д-?\d+)\s*\|", text, re.MULTILINE)}
        collide_nums = set()
    referenced = set(re.findall(r"\bД-?(\d+)\b", text))
    for num in sorted({f"Д{x}" for x in referenced} - defined - collide_nums, key=lambda x: int(x[1:])):
        warns.append(f"ссылка на дефект {num}, которого нет в таблице 1.2")
    for d in sorted(defined, key=lambda x: int(x[1:])):
        if len(re.findall(rf"\bД-?{d[1:]}\b", text)) < 2:
            warns.append(f"дефект {d} описан в 1.2, но нигде не используется в тест-кейсах")

    idents = set()
    for tok in re.findall(r"`([^`\n]+)`", text):
        for part in re.split(r"[./\\ ,()«»]", tok):
            if re.fullmatch(r"[А-Яа-яЁё][\w]{5,}", part) and re.search(r"[а-яё][А-ЯЁ]", part):
                idents.add(part)
    known = STANDARD_NAMES | _metadata_names()
    unresolved = sorted(x for x in idents if x.lower() not in corpus and x.lower() not in known)
    if unresolved and args.deep:
        still = set(unresolved)
        for f in _get_all_bsl_files(CONFIG_DIR):
            low = read_text_auto(f, cache=False).lower()
            still = {x for x in still if x.lower() not in low}
            if not still:
                break
        unresolved = sorted(still)
    for x in unresolved[:40]:
        warns.append(f"идентификатор `{x}` не найден в diff, ТЗ и изменённых модулях"
                     + ("" if args.deep else " (проверьте через `read-proc`/`--deep`)"))

    # --- «Ожидаемый результат»: без внутренних имён
    for (s, e) in proper:
        header = _split_cells(lines[s])
        col = next((k for k, h in enumerate(header) if "Ожидаемый результат" in h), None)
        if col is None:
            continue
        for k in range(s + 2, e):
            cells = _split_cells(lines[k])
            if len(cells) <= col:
                continue
            cell = cells[col]
            reasons = []
            if re.search(r"[А-Яа-яЁё\w]{4,}\([^)]*\)", cell):
                reasons.append("вызов процедуры")
            if re.search(r"(?:стр\.|строк[аи]?)\s*\d+", cell):
                reasons.append("номер строки кода")
            hit = [p for p in changed_procs if re.search(rf"\b{re.escape(p)}\b", cell)]
            if hit:
                reasons.append(f"имя процедуры `{hit[0]}`")
            if reasons:
                errors.append(f"стр. {k + 1}: в «Ожидаемом результате» {', '.join(reasons)} — описывайте только то, что видит пользователь")
            nums = sorted(int(x) for x in re.findall(r"\((\d+)\)", cell))
            if len(nums) >= 2 and nums != list(range(1, max(nums) + 1)):
                warns.append(f"стр. {k + 1}: нумерация (…) в ячейке с пропусками: {nums}")
    for k, ln in enumerate(lines, start=1):
        if re.match(r"^\|?\s*Д-?\d+\s*\|", ln):
            nums = sorted(int(x) for x in re.findall(r"\((\d+)\)", ln))
            if len(nums) >= 2 and nums != list(range(1, max(nums) + 1)):
                warns.append(f"стр. {k}: нумерация пунктов дефекта с пропусками: {nums} (удалён пункт без перенумерации?)")

    print(f"# Проверка `{path.name}`: ошибок {len(errors)}, предупреждений {len(warns)}")
    if errors:
        print("\n## Ошибки (исправить обязательно)")
        print("\n".join(f"- {x}" for x in errors))
    if warns:
        print("\n## Предупреждения (проверить вручную)")
        print("\n".join(f"- {x}" for x in warns))
    if not errors and not warns:
        print("\nЗамечаний нет.")
    if errors:
        raise SystemExit(1)


# --------------------------------------------------------------------------- паспорт объекта и схемы компоновки

_NEW_OBJ_RE = re.compile(r"^Новый объект метаданных: `([^.`]+)\.([^`.]+)`$")
PASSPORT_TYPES = {"Роль", "Документ", "РегистрСведений", "РегистрНакопления", "РегистрБухгалтерии", "РегистрРасчета", "Справочник",
                  "Отчет", "Обработка", "ПланВидовХарактеристик", "БизнесПроцесс", "Задача"}
_FOLDER_TO_RU = {v: k for k, v in META_TYPE_MAP.items()}


def _passport_lines(ru_type: str, name: str) -> list[str]:
    if ru_type == "Роль":
        rights = role_rights(name, CONFIG_DIR)
        return format_role_rights(name, rights) if rights is not None else []
    p = object_passport(ru_type, name, CONFIG_DIR)
    if p is None:
        return []
    lines = format_passport(p)
    obj_dir = CONFIG_DIR / META_TYPE_MAP[ru_type] / name
    for tname in p["dcs_templates"]:
        dcs = parse_dcs(obj_dir / "Templates" / tname / "Ext" / "Template.xml")
        if dcs:
            lines.append(f"\n## Схема компоновки данных `{ru_type}.{name}`, макет `{tname}`")
            lines.extend(format_dcs(dcs))
    return lines


def _new_objects(meta_changes: list[str]) -> list[tuple[str, str]]:
    out = []
    for mc in meta_changes:
        m = _NEW_OBJ_RE.match(mc)
        if m and m.group(1) in PASSPORT_TYPES and (m.group(1), m.group(2)) not in out:
            out.append((m.group(1), m.group(2)))
    return out


def _report_names(meta_changes: list[str], module_paths: list[str]) -> list[str]:
    names = []
    for mc in meta_changes:
        for m in re.finditer(r"Отчет\.([^\s`.→:]+)", mc):
            if m.group(1) not in names:
                names.append(m.group(1))
    for p in module_paths:
        parts = Path(p).parts
        if len(parts) > 1 and parts[0] == "Reports" and parts[1] not in names:
            names.append(parts[1])
    return names


def _reports_without_code(meta_changes: list[str]) -> list[str]:
    res = []
    for _, name in [o for o in _new_objects(meta_changes) if o[0] == "Отчет"]:
        folder = CONFIG_DIR / "Reports" / name
        if folder.exists() and not list(folder.rglob("*.bsl")):
            res.append(name)
    return res


def cmd_passport(args: argparse.Namespace) -> None:
    raw = args.object.strip().replace("\\", "/")
    if "." in raw and "/" not in raw:
        ru, name = raw.split(".", 1)
    elif "/" in raw:
        parts = [x for x in raw.split("/") if x]
        ru, name = _FOLDER_TO_RU.get(parts[0], parts[0]), parts[1] if len(parts) > 1 else ""
    else:
        print("ERROR: укажите объект как `Тип.Имя` (например, `Отчет.ПланФактПродаж`) или `Reports/Имя`.")
        raise SystemExit(1)
    lines = _passport_lines(ru, name)
    if not lines:
        print(f"ERROR: объект `{ru}.{name}` не найден в config-dump (проверьте тип и имя; типы: {', '.join(sorted(META_TYPE_MAP))[:200]}).")
        raise SystemExit(1)
    print("\n".join(lines))


# --------------------------------------------------------------------------- resolve

# Встроенные методы формы (ФормаКлиентскогоПриложения): в модуле формы вызываются без префикса.
# Список неполный: отсутствие имени в нём не доказывает, что метод не встроенный.
FORM_BUILTINS = {
    "проверитьзаполнение", "записать", "прочитать", "закрыть", "открыть", "обновитьотображениеданных",
    "значениевданныеформы", "данныеформывзначение", "значениевреквизитформы", "реквизитформывзначение",
    "копироватьданныеформы", "заблокироватьданныеформыдляредактирования",
    "разблокироватьданныеформыдляредактирования",
}


def _def_regex(name: str) -> re.Pattern:
    return re.compile(rf"^\s*(?:&[^\n]+\s+)*(?:Асинх\s+)?(?:Процедура|Функция)\s+{re.escape(name)}\s*\(",
                      re.IGNORECASE | re.MULTILINE)


def cmd_resolve(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    full_path = _require_module(rel_path)
    name, low = args.name, args.name.lower()
    print(f"# Разрешение имени `{name}` из модуля `{rel_path}`")
    found = False

    toc = [t for t in list_procedures(_read_clean_lines(full_path)) if t["name"].lower() == low]
    for t in toc:
        found = True
        print(f"- Определена в этом модуле: строки {t['start']}–{t['end']} ({'экспорт' if t['is_export'] else 'локальная'})")

    if rel_path.replace("\\", "/").endswith("/Ext/Form/Module.bsl") and low in FORM_BUILTINS:
        found = True
        print("- Встроенный метод формы (платформа). Определения в конфигурации нет и быть не должно; "
              "вызов без префикса в модуле формы допустим. **Это не дефект.**")

    common = CONFIG_DIR / "CommonModules"
    if common.exists():
        for xml_file in sorted(common.glob("*.xml")):
            try:
                if "<Global>true</Global>" not in read_text_auto(xml_file, cache=False):
                    continue
            except OSError:
                continue
            mod_bsl = common / xml_file.stem / "Ext" / "Module.bsl"
            if mod_bsl.exists() and any(t["name"].lower() == low for t in list_procedures(_read_clean_lines(mod_bsl))):
                found = True
                print(f"- Определена в глобальном общем модуле `{xml_file.stem}` — вызов без префикса допустим")

    defs = []
    rx = _def_regex(name)
    for bsl in _get_all_bsl_files(CONFIG_DIR):
        if bsl == full_path:
            continue
        content = read_text_auto(bsl, cache=False)
        if low in content.lower() and rx.search(content):
            defs.append(bsl.relative_to(CONFIG_DIR).as_posix())
            if len(defs) >= 10:
                break
    if defs:
        print("- Определения в других модулях (вызов только с указанием модуля, если он не глобальный): "
              + ", ".join(f"`{d}`" for d in defs))
    if not found and not defs:
        print("- В конфигурации определения нет. Это либо встроенная функция/метод платформы (сверьтесь с Синтакс-помощником "
              "для контекста этого модуля), либо дефект. **Не заявляйте дефект «не определена» без этой проверки.**")


# --------------------------------------------------------------------------- bundle

_CALL_RE = re.compile(r"\b([^\W\d]\w*)\.([^\W\d]\w*)\s*\(")


def _capture(fn, *a, **kw) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*a, **kw)
    return buf.getvalue()


def cmd_bundle(args: argparse.Namespace) -> None:
    """Единый Markdown-контекст для загрузки в чат или в Cline. С --out пишет файл в UTF-8 (без проблем перенаправления
    вывода в Windows PowerShell 5.1, где `>` создаёт UTF-16) и сообщает размер и оценку токенов."""
    if not getattr(args, "out", None):
        _bundle_body(args)
        return
    text = _capture(_bundle_body, args)
    out = Path(args.out)
    if not out.is_absolute():
        out = BASE_DIR / out
    out.write_text(text, encoding="utf-8", newline="\n")
    tokens = len(text) // 2.5
    print(f"Записано: {out.name} — {len(text):,} символов, ≈ {int(tokens / 1000)} тыс. токенов (грубая оценка для русского текста).".replace(",", " "))
    if tokens > 120_000:
        print("ВНИМАНИЕ: контекст велик для одного запроса. Уменьшите `--max-lines` (например, 1500) или соберите бандл по части модулей.")
    if len(text) > 0 and text.count("# МОДУЛЬ ") == 0:
        print("ВНИМАНИЕ: в бандл не попал ни один модуль — проверьте input/diff.txt и config-dump/.")


def _bundle_body(args: argparse.Namespace) -> None:
    diff_file = _get_diff_file()
    diff_data, bundle_meta, deleted = parse_diff(diff_file, CONFIG_DIR)
    modules = list(diff_data) + [p for p in deleted if p not in diff_data]
    print("# Контекст доработки (собран автоматически)\n")
    print("Приложите отдельно `input/tz.md`. Ниже: сводка изменений, затем по каждому модулю — метаданные, вызывающие, "
          "блок «Было», полный код «Стало», затем тела вызываемых процедур общих модулей.\n")
    if CLARIFICATIONS_MD.exists() and read_text_auto(CLARIFICATIONS_MD).strip():
        print("\n---\n# РЕШЕНИЯ И УТОЧНЕНИЯ (приоритетнее ТЗ)\n")
        print("Решения разработчика и аналитика по этой доработке (файл `input/clarifications.md`). Они имеют приоритет над ТЗ "
              "при определении ожидаемого результата: отклонение, названное здесь, — согласованное отклонение (не дефект), "
              "тест-кейсы строятся с его учётом.\n")
        print(read_text_auto(CLARIFICATIONS_MD).strip() + "\n---\n")
    print(_capture(cmd_summary, argparse.Namespace()))

    code_chunks: list[str] = []
    printed_meta: dict[tuple, str] = {}
    for rel in modules:
        print(f"\n\n---\n# МОДУЛЬ `{rel}`\n")
        meta = parse_object_metadata(rel, CONFIG_DIR)
        parts = Path(rel).parts
        is_form = rel.replace("\\", "/").endswith("/Ext/Form/Module.bsl")
        key = tuple(parts[:4]) if is_form and len(parts) >= 4 else tuple(parts[:2])
        if key in printed_meta:
            print(f"Метаданные и элементы формы этого объекта выведены выше (модуль `{printed_meta[key]}`).\n")
        else:
            printed_meta[key] = rel
            print(_capture(_print_meta, rel, meta, None, True))
        text = _capture(_print_diff_and_callers, rel, True, meta, args.max_lines, args.max_lines)
        code_chunks.append(text)
        print(text)

    passports = sorted(_new_objects(bundle_meta), key=lambda x: x[0] == "Роль")
    reports = [n for n in _report_names(bundle_meta, modules) if ("Отчет", n) not in passports]
    passports += [("Отчет", n) for n in reports]
    blocks = [(ru, nm, _passport_lines(ru, nm)) for ru, nm in passports[:14]]
    blocks = [b for b in blocks if b[2]]
    if blocks:
        print("\n\n---\n# ПАСПОРТА НОВЫХ ОБЪЕКТОВ И СХЕМЫ ОТЧЁТОВ\n")
        print("Свойства объектов, макеты (области печатных форм) и схемы компоновки данных отчётов: то, чего нет в модулях. "
              "Имена свойств — как в выгрузке (Periodicity, WriteMode, RealTimePosting и т.д.).\n")
        for _, _, lines in blocks:
            print("\n".join(lines) + "\n")

    common = CONFIG_DIR / "CommonModules"
    if common.exists():
        names = {p.name.lower(): p.name for p in common.iterdir() if p.is_dir()}
        changed_mods = {rel.split("/")[1].lower() for rel in modules if rel.startswith("CommonModules/")}
        pairs: list[tuple[str, str]] = []
        for chunk in code_chunks:
            for m in _CALL_RE.finditer(chunk):
                mod, proc = m.group(1), m.group(2)
                key = names.get(mod.lower())
                if key and key.lower() not in changed_mods and (key, proc) not in pairs:
                    pairs.append((key, proc))
        printed = 0
        for mod, proc in pairs:
            bsl = common / mod / "Ext" / "Module.bsl"
            if not bsl.exists():
                continue
            lines = _read_clean_lines(bsl)
            for t in list_procedures(lines):
                if t["name"].lower() == proc.lower() and t["end"]:
                    if printed == 0:
                        print("\n\n---\n# ЗАВИСИМОСТИ: вызываемые процедуры общих модулей\n")
                    body = lines[t["start"] - 1 : min(t["end"], t["start"] + 49)]
                    print(f"## `{mod}.{proc}` (`CommonModules/{mod}/Ext/Module.bsl`, строки {t['start']}–{t['end']})")
                    print("```bsl\n" + "\n".join(f"  {i}: {ln}" for i, ln in enumerate(body, start=t["start"])) + "\n```\n")
                    printed += 1
                    break
            if printed >= 30:
                break


# --------------------------------------------------------------------------- plan-diff

def _norm_cell(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("`", "")).strip().lower()


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _norm_cell(a), _norm_cell(b), autojunk=False).ratio()


def _plan_tables(path: Path) -> dict:
    """Записи плана по видам: дефекты, отклонения, вопросы, тест-кейсы (id -> {text, status})."""
    lines = split_lines(read_text_auto(path))
    proper, _ = _scan_tables(lines)
    res: dict = {"defects": {}, "deviations": {}, "questions": {}, "tests": {}, "lines": len(lines)}
    for (s, e) in proper:
        header = _split_cells(lines[s])
        h = " ".join(header)
        if "Суть проблемы" in h:
            kind = "defects"
        elif "Ожидаемый результат" in h:
            kind = "tests"
        elif len(header) > 1 and "Отклонение" in header[1]:
            kind = "deviations"
        elif len(header) > 1 and "Вопрос" in header[1]:
            kind = "questions"
        else:
            continue
        st_col = next((i for i, x in enumerate(header) if "Статус" in x), None)
        for k in range(s + 2, e):
            cells = _split_cells(lines[k])
            if len(cells) != len(header) or not cells[0]:
                continue
            res[kind][cells[0]] = {"text": " | ".join(cells[1:]),
                                   "status": cells[st_col] if st_col is not None else ""}
    return res


def _match_records(old: dict, new: dict, thr: float = 0.8):
    """Сопоставляет записи двух версий: сначала по сходству содержания (пережил ли ID перенумерацию), затем по ID."""
    pairs: list[tuple[str, str, float]] = []
    used_o: set[str] = set()
    used_n: set[str] = set()
    for i in new:                                   # быстрый путь: тот же ID и близкий текст
        if i in old:
            r = _ratio(old[i]["text"], new[i]["text"])
            if r >= thr:
                pairs.append((i, i, r))
                used_o.add(i)
                used_n.add(i)
    cands = []
    for n in new:
        if n in used_n:
            continue
        for o in old:
            if o not in used_o:
                r = _ratio(old[o]["text"], new[n]["text"])
                if r >= thr:
                    cands.append((r, o, n))
    for r, o, n in sorted(cands, reverse=True):
        if o in used_o or n in used_n:
            continue
        pairs.append((o, n, r))
        used_o.add(o)
        used_n.add(n)
    for i in new:                                   # тот же ID, другое содержание
        if i in old and i not in used_n and i not in used_o:
            pairs.append((i, i, _ratio(old[i]["text"], new[i]["text"])))
            used_o.add(i)
            used_n.add(i)
    return pairs, [i for i in new if i not in used_n], [i for i in old if i not in used_o]


def cmd_plan_diff(args: argparse.Namespace) -> None:
    old_p, new_p = Path(args.old), Path(args.new)
    for p in (old_p, new_p):
        if not p.exists():
            print(f"ERROR: файл не найден: {p}")
            raise SystemExit(1)
    old, new = _plan_tables(old_p), _plan_tables(new_p)
    titles = {"defects": "Дефекты", "deviations": "Согласованные отклонения", "questions": "Вопросы на согласование", "tests": "Тест-кейсы (чек-лист, регресс, негативные)"}
    print(f"# Сравнение планов: `{old_p.name}` → `{new_p.name}`\n")
    print(f"Строк: {old['lines']} → {new['lines']}.\n")
    print("| Раздел | было | стало | без изменений | изменено | перенумеровано | добавлено | удалено |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    details: list[str] = []
    notes: list[str] = []
    for kind in ("defects", "deviations", "questions", "tests"):
        pairs, added, removed = _match_records(old[kind], new[kind])
        def _st_changed(o: str, n: str) -> bool:
            return old[kind][o]["status"] != new[kind][n]["status"]

        same = sum(1 for o, n, r in pairs if o == n and r >= 0.98 and not _st_changed(o, n))
        renum = [(o, n, r) for o, n, r in pairs if o != n]
        changed = [(o, n, r) for o, n, r in pairs if o == n and (r < 0.98 or _st_changed(o, n))]
        print(f"| {titles[kind]} | {len(old[kind])} | {len(new[kind])} | {same} | {len(changed)} | {len(renum)} | {len(added)} | {len(removed)} |")
        if kind != "tests":
            sub: list[str] = []
            for o, n, r in renum:
                st = (f"; статус: «{old[kind][o]['status'][:40]}» → «{new[kind][n]['status'][:40]}»" if _st_changed(o, n) else "")
                sub.append(f"- `{o}` → `{n}` (сходство {int(r * 100)}%){st}: {new[kind][n]['text'][:110]}")
            for o, n, r in changed:
                st = (f"; статус: «{old[kind][o]['status'][:40]}» → «{new[kind][n]['status'][:40]}»" if _st_changed(o, n) else "")
                sub.append(f"- `{n}` изменён (сходство {int(r * 100)}%){st}: {new[kind][n]['text'][:110]}")
            sub += [f"- `{i}` **добавлен**: {new[kind][i]['text'][:130]}" for i in added]
            sub += [f"- `{i}` **удалён**: {old[kind][i]['text'][:130]}" for i in removed]
            if sub:
                details.append(f"\n## {titles[kind]}: что изменилось\n" + "\n".join(sub))
        else:
            worst = sorted(changed, key=lambda x: x[2])[:12]
            if changed:
                details.append("\n## Тест-кейсы: самые изменённые (по возрастанию сходства)\n" + "\n".join(
                    f"- `{n}`: сходство {int(r * 100)}%" for o, n, r in worst))
            if added:
                details.append("\n## Тест-кейсы: добавлены\n" + "\n".join(f"- `{i}`: {new[kind][i]['text'][:120]}" for i in added))
            if removed:
                details.append("\n## Тест-кейсы: удалены\n" + "\n".join(f"- `{i}`: {old[kind][i]['text'][:120]}" for i in removed))
            if old[kind] and (len(changed) + len(renum)) / max(1, len(old[kind])) >= 0.5:
                notes.append(f"изменено {len(changed) + len(renum)} из {len(old[kind])} тест-кейсов — похоже на полную перегенерацию, а не точечную правку; "
                             "проверьте выборочно, что неизменные по смыслу кейсы не потеряли детали")
        if kind == "defects" and renum:
            notes.append(f"перенумерованы дефекты ({len(renum)}): ссылки `Д-N` в других разделах могли устареть — проверьте матрицу 1.4, тест-кейсы и вопросы")
    print("".join("\n" + d for d in details))
    if notes:
        print("\n## Замечания\n" + "\n".join(f"- {x}" for x in notes))


# --------------------------------------------------------------------------- CLI

def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="CLI-инструменты QA-харнесса для анализа конфигурации 1С")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sum = sub.add_parser("summary", help="Сводка изменённых модулей и метаданных")
    p_sum.set_defaults(func=cmd_summary)

    p_insp = sub.add_parser("inspect", help="Пакетный вывод: метаданные + точки вызова + было/стало кода")
    p_insp.add_argument("path", help="Относительный путь к .bsl")
    p_insp.add_argument("--max-lines", type=int, default=DEFAULT_MAX_CODE_LINES, help="Лимит строк кода в выводе")
    p_insp.set_defaults(func=cmd_inspect)

    p_diff = sub.add_parser("diff-code", help="Изменённые процедуры модуля с пометками > и блоком Было")
    p_diff.add_argument("path", help="Относительный путь к .bsl")
    p_diff.add_argument("--max-lines", type=int, default=DEFAULT_MAX_CODE_LINES, help="Лимит строк кода в выводе")
    p_diff.set_defaults(func=cmd_diff_code)

    p_meta = sub.add_parser("meta", help="Реквизиты, движения, проверки и русские заголовки UI")
    p_meta.add_argument("path", help="Относительный путь к .bsl объекта или формы")
    p_meta.add_argument("--find", help="Показать только элементы формы, содержащие эту строку")
    p_meta.add_argument("--all", action="store_true", help="Показать все элементы формы без усечения")
    p_meta.set_defaults(func=cmd_meta)

    p_procs = sub.add_parser("procs", help="Оглавление модуля: процедуры, экспорт, привязки к элементам формы")
    p_procs.add_argument("path", help="Относительный путь к .bsl")
    p_procs.set_defaults(func=cmd_procs)

    p_call = sub.add_parser("callers", help="Поиск вызовов процедуры: код, регламентные задания, подписки, локальные")
    p_call.add_argument("path", help="Относительный путь к .bsl")
    p_call.add_argument("proc", help="Имя процедуры или функции")
    p_call.add_argument("--limit", type=int, default=25, help="Максимум результатов")
    p_call.set_defaults(func=cmd_callers)

    p_read = sub.add_parser("read-proc", help="Чтение кода любой нетронутой процедуры из config-dump")
    p_read.add_argument("path", help="Относительный путь к .bsl")
    p_read.add_argument("proc", help="Имя процедуры или функции")
    p_read.set_defaults(func=cmd_read_proc)

    p_raw = sub.add_parser("diff-raw", help="Поиск сырых изменений в diff.txt с путём по дереву отчёта")
    p_raw.add_argument("query", help="Строка для поиска")
    p_raw.add_argument("--context", type=int, default=35, help="Сколько строк показывать после совпадения")
    p_raw.add_argument("--skip", type=int, default=0, help="Пропустить первые N совпадений (пагинация)")
    p_raw.set_defaults(func=cmd_diff_raw)

    p_pd = sub.add_parser("plan-diff", help="Сравнить две версии плана: дефекты, отклонения, вопросы, тест-кейсы (что изменилось, перенумерация)")
    p_pd.add_argument("old", help="прежняя версия плана")
    p_pd.add_argument("new", help="новая версия плана")
    p_pd.set_defaults(func=cmd_plan_diff)

    p_pass = sub.add_parser("passport", help="Свойства, структура, макеты и схема компоновки объекта: `Отчет.Имя`, `Документ.Имя`")
    p_pass.add_argument("object", help="Тип.Имя (Отчет.ПланФакт) или Reports/Имя")
    p_pass.set_defaults(func=cmd_passport)

    p_res = sub.add_parser("resolve", help="Где определено имя процедуры: модуль, глобальный общий модуль, встроенный метод формы или нигде")
    p_res.add_argument("path", help="Относительный путь к .bsl, из которого имя вызывается")
    p_res.add_argument("name", help="Имя процедуры или функции")
    p_res.set_defaults(func=cmd_resolve)

    p_bun = sub.add_parser("bundle", help="Единый Markdown-контекст доработки: `bundle --out context.md`")
    p_bun.add_argument("--max-lines", type=int, default=4000, help="Лимит строк кода на модуль")
    p_bun.add_argument("--out", help="Записать бандл в файл (UTF-8), например context.md")
    p_bun.set_defaults(func=cmd_bundle)

    p_lint = sub.add_parser("lint-plan", help="Детерминированная проверка TEST_PLAN.md: таблицы, маркеры, повреждённый текст, идентификаторы")
    p_lint.add_argument("path", nargs="?", help="Путь к плану (по умолчанию TEST_PLAN.md)")
    p_lint.add_argument("--deep", action="store_true", help="Искать нерешённые идентификаторы по всему config-dump (медленно)")
    p_lint.set_defaults(func=cmd_lint_plan)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
