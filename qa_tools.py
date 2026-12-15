import argparse
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from parser_1c import (
    PROC_END_RE,
    PROC_START_RE,
    _read_clean_lines,
    extract_affected_procedures,
    find_reverse_dependencies,
    parse_diff,
    parse_object_metadata,
    read_text_auto,
    split_lines,
)

CONFIG_DIR = BASE_DIR / "config-dump"
DIFF_TXT = BASE_DIR / "input" / "diff.txt"
DIFF_GIT = BASE_DIR / "input" / "config.diff"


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


def _print_meta(rel_path: str, meta: dict | None = None) -> dict:
    if meta is None:
        meta = parse_object_metadata(rel_path, CONFIG_DIR)

    print(f"# Метаданные и UI: `{rel_path}`")
    print(f"**Синоним объекта:** {meta['synonym'] or 'Не определён'}")
    print(f"**Движения по регистрам:** {', '.join(meta['registers']) if meta['registers'] else 'Нет'}\n")

    print("## 1. Обязательные реквизиты (FillChecking = ShowError)")
    print("\n".join(f"- {r}" for r in meta["required_fields"]) or "- Нет")

    print("\n## 2. Бизнес-проверки в модуле объекта (отказы и исключения)")
    print("\n".join(f"- {c}" for c in meta["validation_checks"]) or "- Не найдены")

    total_el = meta.get("form_elements_total", len(meta["form_elements"]))
    shown_el = len(meta["form_elements"])
    suffix_el = f" (показано {shown_el} из {total_el})" if total_el > shown_el else ""
    print(f"\n## 3. Элементы формы (русские заголовки для инструкций){suffix_el}")
    print("\n".join(f"- {e}" for e in meta["form_elements"]) or "- Формы не найдены")
    return meta


def _print_diff_and_callers(rel_path: str, include_callers: bool = False, meta: dict | None = None) -> None:
    full_path = CONFIG_DIR / rel_path
    if not full_path.exists():
        print(f"ERROR: Файл не найден: config-dump/{rel_path}")
        raise SystemExit(1)

    if meta is None:
        meta = parse_object_metadata(rel_path, CONFIG_DIR)

    diff_file = _get_diff_file()
    diff_data, _, deleted_snippets = parse_diff(diff_file, CONFIG_DIR)
    changed_lines = diff_data.get(rel_path)
    old_blocks = deleted_snippets.get(rel_path, [])

    if not changed_lines and not old_blocks:
        print(f"\nINFO: В файле `{rel_path}` нет зафиксированных изменений в diff.")
        return

    procs = extract_affected_procedures(full_path, changed_lines or [])
    bindings = meta.get("proc_ui_bindings", {})

    if include_callers:
        refs, status = find_reverse_dependencies(procs, full_path, CONFIG_DIR, limit=25)
        print("\n## 4. Точки вызова изменённых процедур (регресс)")
        if status == "skipped_no_export":
            print("- Поиск по внешним модулям не выполнялся (среди изменённых процедур нет экспортных; проверьте привязки к элементам формы выше)")
        elif status == "truncated":
            print("\n".join(f"- {r}" for r in refs))
            print("- ... [вывод обрезан по лимиту 25 вызовов]")
        elif refs:
            print("\n".join(f"- {r}" for r in refs))
        else:
            print("- Вызовов в других модулях не найдено")

    if old_blocks:
        print(f"\n# Удалённый / заменённый код (Было): `{rel_path}`\n```bsl")
        joined_old = "\n---\n".join(old_blocks)
        old_lines = joined_old.splitlines()
        if len(old_lines) > 120:
            print("\n".join(old_lines[:120]))
            print(f"... [обрезано, всего {len(old_lines)} строк; используйте diff-raw для деталей]")
        else:
            print(joined_old)
        print("```")

    print(f"\n# Актуальный код изменённых процедур (Стало, строки с `>` изменены): `{rel_path}`\n")
    for p in procs:
        ui_sources = list(dict.fromkeys(bindings.get(p["name"], [])))
        ui_tag = f" ← {', '.join(ui_sources)}" if ui_sources else ""
        print(f"## `{p['name']}`{ui_tag} (строки {p['start']}–{p['end']})")
        print(f"```bsl\n{p['code']}\n```\n")


def cmd_summary(_args: argparse.Namespace) -> None:
    diff_file = _get_diff_file()
    diff_data, meta_changes, _ = parse_diff(diff_file, CONFIG_DIR)

    if not diff_data and not meta_changes:
        print("ERROR: Изменения не найдены. Проверьте diff и config-dump/.")
        raise SystemExit(1)

    rel_diff = diff_file.relative_to(BASE_DIR).as_posix()
    print(f"# Сводка изменений конфигурации (источник: `{rel_diff}`)\n")

    print("## Изменённые модули (.bsl)")
    for rel_path, changed_lines in diff_data.items():
        full_path = CONFIG_DIR / rel_path
        procs = extract_affected_procedures(full_path, changed_lines)
        meta = parse_object_metadata(rel_path, CONFIG_DIR, light=True)
        proc_names = ", ".join(f"`{p['name']}`" for p in procs) or "нет"
        syn = meta["synonym"] or "Модуль"
        print(f"- **{rel_path}** ({syn}) — затронуты процедуры: {proc_names}")

    if meta_changes:
        print("\n## Изменения метаданных, форм и ролей")
        for mc in meta_changes[:30]:
            if len(mc) > 260:
                mc = mc[:257] + "... [обрезано; подробности через diff-raw]"
            print(f"- {mc}")
        if len(meta_changes) > 30:
            print(f"- ... [показано 30 из {len(meta_changes)} записей]")


def cmd_inspect(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    meta = _print_meta(rel_path)
    _print_diff_and_callers(rel_path, include_callers=True, meta=meta)


def cmd_diff_code(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    _print_diff_and_callers(rel_path, include_callers=False)


def cmd_meta(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    _print_meta(rel_path)


def cmd_callers(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    full_path = CONFIG_DIR / rel_path
    if not full_path.exists():
        print(f"ERROR: Файл не найден: config-dump/{rel_path}")
        raise SystemExit(1)

    procs = [{"name": args.proc, "is_export": True}]
    refs, status = find_reverse_dependencies(procs, full_path, CONFIG_DIR, limit=args.limit)

    print(f"# Точки вызова `{args.proc}` (из `{rel_path}`)\n")
    if refs:
        print("\n".join(f"- {r}" for r in refs))
        if status == "truncated":
            print(f"- ... [обрезано по лимиту {args.limit}]")
    else:
        print("- Вызовов в других модулях не найдено (возможно, локальный вызов или подписка)")


def cmd_read_proc(args: argparse.Namespace) -> None:
    rel_path = _normalize_bsl_rel(args.path)
    full_path = CONFIG_DIR / rel_path
    if not full_path.exists():
        print(f"ERROR: Файл не найден: config-dump/{rel_path}")
        raise SystemExit(1)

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


def cmd_diff_raw(args: argparse.Namespace) -> None:
    diff_file = _get_diff_file()
    lines = split_lines(read_text_auto(diff_file))
    query = args.query.lower()

    hits = [i for i, ln in enumerate(lines) if query in ln.lower()]
    if not hits:
        print(f"INFO: По запросу `{args.query}` в diff ничего не найдено.")
        return

    print(f"# Фрагменты diff по запросу `{args.query}` (совпадений: {len(hits)})\n```diff")
    shown_until = -1
    printed = 0
    for h in hits:
        if h <= shown_until:
            continue
        start = max(shown_until + 1, h - 5)
        end = min(len(lines), h + args.context)
        if start > shown_until + 1 and shown_until != -1:
            print("... ---")
        for idx in range(start, end):
            print(f"{idx + 1}: {lines[idx]}")
            printed += 1
            if printed >= 160:
                print("... [вывод ограничен 160 строками, уточните запрос]")
                print("```")
                return
        shown_until = end - 1
    print("```")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="CLI-инструменты QA-харнесса для анализа конфигурации 1С")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sum = sub.add_parser("summary", help="Сводка изменённых модулей и метаданных")
    p_sum.set_defaults(func=cmd_summary)

    p_insp = sub.add_parser("inspect", help="Пакетный вывод: метаданные + точки вызова + было/стало кода")
    p_insp.add_argument("path", help="Относительный путь к .bsl")
    p_insp.set_defaults(func=cmd_inspect)

    p_diff = sub.add_parser("diff-code", help="Изменённые процедуры модуля с пометками > и блоком Было")
    p_diff.add_argument("path", help="Относительный путь к .bsl")
    p_diff.set_defaults(func=cmd_diff_code)

    p_meta = sub.add_parser("meta", help="Реквизиты, движения, проверки и русские заголовки UI")
    p_meta.add_argument("path", help="Относительный путь к .bsl объекта или формы")
    p_meta.set_defaults(func=cmd_meta)

    p_call = sub.add_parser("callers", help="Поиск мест вызова экспортной процедуры в конфигурации")
    p_call.add_argument("path", help="Относительный путь к .bsl")
    p_call.add_argument("proc", help="Имя процедуры или функции")
    p_call.add_argument("--limit", type=int, default=25, help="Максимум результатов")
    p_call.set_defaults(func=cmd_callers)

    p_read = sub.add_parser("read-proc", help="Чтение кода любой нетронутой процедуры из config-dump")
    p_read.add_argument("path", help="Относительный путь к .bsl")
    p_read.add_argument("proc", help="Имя процедуры или функции")
    p_read.set_defaults(func=cmd_read_proc)

    p_raw = sub.add_parser("diff-raw", help="Поиск сырых изменений в diff.txt (запросы списков, реквизиты)")
    p_raw.add_argument("query", help="Строка для поиска")
    p_raw.add_argument("--context", type=int, default=35, help="Сколько строк показывать после совпадения")
    p_raw.set_defaults(func=cmd_diff_raw)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
