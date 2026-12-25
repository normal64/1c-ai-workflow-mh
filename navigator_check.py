#!/usr/bin/env python3
"""Проверка матрицы «Навигатор тестировщика» (NAVIGATOR.md).

Самостоятельный скрипт: использует только стандартную библиотеку и не зависит от qa_tools.py / parser_1c.py.
Читает три текстовых файла: матрицу, context.md и (необязательно) tz.md.

    python navigator\\navigator_check.py NAVIGATOR.md --context context.md --tz input\\tz.md

Что проверяется детерминированно:
  - таблицы: пустая строка внутри, нет разделителя, разное число столбцов;
  - обязательные столбцы матрицы;
  - названия в «ёлочках» в столбцах «Точка входа» / «Действие» / «Как открыть» действительно есть в context.md
    (главный риск — придуманные названия кнопок);
  - идентификаторы в `обратных кавычках` в столбце «Опора в коде» есть в context.md;
  - коды точек входа (В1…) и условий (Б1…) определены и использованы;
  - повреждённые слова (смесь кириллицы и латиницы, диакритика);
  - пронумерованные требования ТЗ, которые нигде не упомянуты в столбце «Пункт ТЗ».
Код возврата: 1 при ошибках, иначе 0.
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

CYR = re.compile(r"[А-Яа-яЁё]")
LAT = re.compile(r"[A-Za-z]")
ACCENT = re.compile(r"[A-Za-z]*[À-ÖØ-öø-ÿĀ-ž][A-Za-zÀ-ÿĀ-ž]*")
WORD = re.compile(r"[^\W_]+", re.UNICODE)
SEP_RE = re.compile(r"^\s*\|[\s:\-|]+\|\s*$")
QUOTED_RE = re.compile(r"«([^»\n]{2,120})»")
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
CODE_RE = re.compile(r"\b([ВБ]\d+)\b")
STOP_PHRASES = {"да", "нет", "все", "любой", "любая"}
LATIN_OK = {
    "NULL", "HTTP", "HTTPS", "COM", "XML", "XDTO", "JSON", "WS", "WEB", "FTP", "SMTP", "POP3", "IMAP", "URL", "URI", "GUID",
    "UUID", "SQL", "ZIP", "DOM", "SAX", "XSLT", "XPATH", "SOAP", "TCP", "IP", "ID", "UI", "API", "ODBC", "OLE", "ODATA", "SSL",
    "TLS", "PDF", "HTML", "CSV", "XLSX", "XLS", "MXL", "DCS",
}


def latin_parts_ok(word: str) -> bool:
    """ЕСТЬNULL, HTTPСоединение, COMОбъект, ЧтениеJSON — допустимые имена 1С со смесью алфавитов."""
    return all(p.upper() in LATIN_OK for p in re.findall(r"[A-Za-z]+", word))


BAD_SCRIPTS = ("CJK", "ARABIC", "HEBREW", "GREEK", "DEVANAGARI", "THAI", "HANGUL", "HIRAGANA", "KATAKANA")
REQUIRED_COLUMNS = ["Пункт ТЗ", "Точка входа", "Услови", "Действие", "Где смотреть"]
UI_COLUMNS = ("Точка входа", "Действие", "Как открыть")


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="replace")


def norm(s: str) -> str:
    s = s.lower().replace("ё", "е")
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .,;:!?-—\"'")


def split_cells(row: str) -> list[str]:
    body = row.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", body)]


SEP_ANY_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def is_separator(line: str) -> bool:
    return "|" in line and bool(SEP_ANY_RE.match(line))


def scan_tables(lines: list[str]) -> tuple[list[tuple[int, int]], list[str]]:
    """Таблицы Markdown, в том числе без внешних вертикальных черт (`A | B` / `--- | ---`).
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
        if "|" in ln and i + 1 < n and is_separator(lines[i + 1]) and not is_separator(ln):
            s, j = i, i + 2
            while j < n and lines[j].strip() and "|" in lines[j]:
                j += 1
            proper.append((s, j))
            ncols = len(split_cells(lines[s]))
            for k in range(s + 2, j):
                got = len(split_cells(lines[k]))
                if got != ncols:
                    problems.append(f"стр. {k + 1}: в строке таблицы {got} столбцов, в шапке {ncols}")
            m = j
            while m < n and not lines[m].strip():
                m += 1
            if (m > j and m < n and "|" in lines[m] and not lines[m].lstrip().startswith("#")
                    and not (m + 1 < n and is_separator(lines[m + 1])) and len(split_cells(lines[m])) == ncols):
                e = m
                while e < n and lines[e].strip() and "|" in lines[e]:
                    e += 1
                problems.append(f"стр. {j + 1}–{m}: пустая строка внутри таблицы — строки с {m + 1} оторваны от шапки")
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


def check(plan_path: Path, context_path: Path | None, tz_path: Path | None) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []
    info: list[str] = []

    text = read_text(plan_path)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    ctx_raw = read_text(context_path) if context_path and context_path.exists() else ""
    tz_raw = read_text(tz_path) if tz_path and tz_path.exists() else ""
    ctx_norm, ctx_low = norm(ctx_raw), ctx_raw.lower().replace("ё", "е")
    tz_norm = norm(tz_raw)
    if not ctx_raw:
        warns.append("context.md не найден — названия интерфейса и идентификаторы не проверены (укажите `--context`)")

    # ---------------------------------------------------------------- таблицы
    proper, table_problems = scan_tables(lines)
    errors.extend(table_problems)
    if not proper and not any(ln.lstrip().startswith("#") for ln in lines) and len([x for x in lines if x.strip()]) >= 20:
        errors.append("в файле нет разметки Markdown (ни заголовков, ни таблиц): вероятно, текст скопирован из чата выделением; "
                      "используйте кнопку «Копировать» или попросите модель вернуть документ в блоке кода ````markdown")

    matrix_tables = []
    for (s, e) in proper:
        header = split_cells(lines[s])
        if any("Пункт ТЗ" in h for h in header) and any("Действие" in h for h in header):
            matrix_tables.append((s, e, header))
    if not matrix_tables:
        errors.append("не найдена таблица матрицы (нужны столбцы «Пункт ТЗ» и «Действие в интерфейсе»)")

    # ---------------------------------------------------------------- столбцы матрицы
    for (s, e, header) in matrix_tables:
        missing = [c for c in REQUIRED_COLUMNS if not any(c in h for h in header)]
        if missing:
            errors.append(f"стр. {s + 1}: в шапке матрицы нет столбцов: {', '.join(missing)}")
        if not any("Опора в коде" in h for h in header):
            warns.append(f"стр. {s + 1}: нет столбца «Опора в коде» — условия веток нельзя проверить по коду")

    # ---------------------------------------------------------------- содержимое строк
    defined_codes: dict[str, int] = {}
    used_codes: set[str] = set()
    rows_total = rows_check = rows_missing = rows_diverge = 0
    first_col_tz: list[str] = []

    for (s, e) in proper:
        header = split_cells(lines[s])
        is_matrix = any((s, e) == (m[0], m[1]) for m in matrix_tables)
        for k in range(s + 2, e):
            cells = split_cells(lines[k])
            if len(cells) != len(header):
                continue
            first = cells[0]
            if re.fullmatch(r"[ВБ]\d+", first):
                defined_codes.setdefault(first, k + 1)
            row_text = " ".join(cells)
            if is_matrix:
                rows_total += 1
                rows_check += "(проверить)" in row_text
                rows_missing += "Реализация не найдена" in row_text
                rows_diverge += "Расхождение с ТЗ" in row_text
                for ci, h in enumerate(header):
                    if "Пункт ТЗ" in h:
                        first_col_tz.append(cells[ci])
                    if not cells[ci]:
                        warns.append(f"стр. {k + 1}: пустая ячейка в столбце «{h}» (пишите «—», если сказать нечего)")
                    if "Точка входа" in h or "Услови" in h:
                        used_codes.update(CODE_RE.findall(cells[ci]))
            for ci, h in enumerate(header):
                cell = cells[ci]
                # названия интерфейса
                if any(c in h for c in UI_COLUMNS) and ctx_raw:
                    for phrase in QUOTED_RE.findall(cell):
                        p = norm(phrase)
                        if len(p) < 4 or p in STOP_PHRASES or re.fullmatch(r"[\d\W]+", p):
                            continue
                        if p in ctx_norm:
                            continue
                        if tz_norm and p in tz_norm:
                            warns.append(f"стр. {k + 1}: название «{phrase}» есть только в ТЗ, в context.md его нет — проверьте, что такой элемент есть в интерфейсе")
                        else:
                            warns.append(f"стр. {k + 1}: название «{phrase}» не найдено ни в context.md, ни в ТЗ — возможно, выдумано")
                # идентификаторы в столбце «Опора в коде»
                if "Опора в коде" in h and ctx_raw:
                    for tok in BACKTICK_RE.findall(cell):
                        for part in re.split(r"[./\s(),:=<>]+", tok):
                            if re.fullmatch(r"[А-Яа-яЁё]\w{5,}", part) and re.search(r"[а-яё][А-ЯЁ]", part):
                                if part.lower().replace("ё", "е") not in ctx_low:
                                    warns.append(f"стр. {k + 1}: идентификатор `{part}` не найден в context.md")

    # ---------------------------------------------------------------- коды условий и точек входа
    for code in sorted(used_codes - set(defined_codes)):
        errors.append(f"код {code} использован в матрице, но не определён в таблицах «Точки входа» / «Общие условия»")
    for code in sorted(set(defined_codes) - used_codes):
        warns.append(f"код {code} определён (стр. {defined_codes[code]}), но нигде не используется")

    # ---------------------------------------------------------------- повреждённые слова
    in_fence = False
    for n, ln in enumerate(lines, start=1):
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for w in WORD.findall(ln):
            if CYR.search(w) and LAT.search(w) and not latin_parts_ok(w):
                errors.append(f"стр. {n}: слово `{w}` смешивает кириллицу и латиницу (повреждённый идентификатор или опечатка)")
            elif ACCENT.fullmatch(w):
                errors.append(f"стр. {n}: слово `{w}` содержит символы с диакритикой (искажение при генерации)")
        for ch in ln:
            if unicodedata.name(ch, "").split(" ")[0] in BAD_SCRIPTS:
                errors.append(f"стр. {n}: символ `{ch}` чужой письменности (искажение при генерации)")
                break

    # ---------------------------------------------------------------- покрытие ТЗ
    if tz_raw and first_col_tz:
        joined = " ".join(first_col_tz)
        missing_reqs = []
        for ln in tz_raw.replace("\r", "").split("\n"):
            m = re.match(r"^\s*(\d+)\.\s+(.*должн.*)$", ln)
            if m:
                n = m.group(1)
                if not re.search(rf"(?:п\.?|пункт\w*|№|§)\s*{n}\b", joined, re.IGNORECASE):
                    missing_reqs.append(f"{n} («{m.group(2)[:70].strip()}…»)")
        if missing_reqs:
            warns.append("требования ТЗ без упоминания в столбце «Пункт ТЗ» (ожидается «п.N» или «№N»): " + "; ".join(missing_reqs[:15]))

    info.append(f"строк матрицы: {rows_total}; с пометкой «(проверить)»: {rows_check}; "
                f"«Реализация не найдена»: {rows_missing}; «Расхождение с ТЗ»: {rows_diverge}")
    return errors, warns, info


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Проверка матрицы «Навигатор тестировщика»")
    ap.add_argument("matrix", nargs="?", default="NAVIGATOR.md", help="файл матрицы (по умолчанию NAVIGATOR.md)")
    ap.add_argument("--context", default="context.md", help="файл context.md (по умолчанию context.md)")
    ap.add_argument("--tz", default="input/tz.md", help="файл ТЗ (по умолчанию input/tz.md)")
    args = ap.parse_args(argv)

    plan = Path(args.matrix)
    if not plan.exists():
        print(f"ERROR: файл не найден: {plan}")
        return 1
    errors, warns, info = check(plan, Path(args.context), Path(args.tz))

    print(f"# Проверка `{plan.name}`: ошибок {len(errors)}, предупреждений {len(warns)}")
    for line in info:
        print(f"\n{line}")
    if errors:
        print("\n## Ошибки (исправить обязательно)")
        print("\n".join(f"- {x}" for x in errors))
    if warns:
        print("\n## Предупреждения (проверить вручную)")
        print("\n".join(f"- {x}" for x in warns[:60]))
        if len(warns) > 60:
            print(f"- ... [показано 60 из {len(warns)}]")
    if not errors and not warns:
        print("\nЗамечаний нет.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
