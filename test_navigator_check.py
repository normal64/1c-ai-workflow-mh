"""Тесты проверяющего скрипта навигатора. Запуск: python -m pytest navigator -q"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import navigator_check as N  # noqa: E402

HEADER = "| № | Пункт ТЗ | Точка входа | Условия в базе | Действие в интерфейсе | Где смотреть результат | Опора в коде |"
SEP = "| --- | --- | --- | --- | --- | --- | --- |"

CONTEXT = """# Контекст
- Button: «Выполнить выгрузку за период» (Команда: `Form.Command.ВыполнитьВыгрузкуЗаПериод`)
- InputField: «Период выгрузки» (Путь: `ПериодВыгрузки`)
Процедура ВыполнитьВыгрузкуЗаПериод(Настройки) Экспорт
"""
TZ = """# ТЗ
 1. Система должна обеспечить выгрузку файлов.
 2. Система должна обеспечить журнал ошибок.
Кнопка «Только в ТЗ» описана здесь.
"""


def _doc(rows: list[str], extra_before: str = "") -> str:
    entry = ("| Код | Точка входа | Как открыть | Основание |\n| --- | --- | --- | --- |\n"
             "| В1 | Форма | Команда «Выполнить выгрузку за период» | сводка |\n")
    cond = ("| Код | Условие | Как подготовить | Ветка |\n| --- | --- | --- | --- |\n"
            "| Б1 | Настройки заполнены | создать | продолжение |\n")
    return f"# Навигатор\n\n## 0\n{entry}\n## 1\n{cond}\n{extra_before}## 2\n{HEADER}\n{SEP}\n" + "\n".join(rows) + "\n"


def _run(tmp_path, doc: str, with_ctx=True, with_tz=True):
    plan = tmp_path / "NAVIGATOR.md"
    plan.write_text(doc, encoding="utf-8")
    ctx = tmp_path / "context.md"
    ctx.write_text(CONTEXT, encoding="utf-8")
    tz = tmp_path / "tz.md"
    tz.write_text(TZ, encoding="utf-8")
    return N.check(plan, ctx if with_ctx else None, tz if with_tz else None)


GOOD_ROW = ("| 1 | п.1 выгрузка | В1 | Б1 | 1) нажать «Выполнить выгрузку за период» | файл в каталоге | "
            "`ЧикагоВыгрузка.ВыполнитьВыгрузкуЗаПериод`: ветка |")


def test_clean_matrix_has_no_errors(tmp_path):
    errors, warns, info = _run(tmp_path, _doc([GOOD_ROW.replace("`ЧикагоВыгрузка.", "`")]))
    assert errors == [], errors
    assert not any("не найдено" in w for w in warns)
    assert "строк матрицы: 1" in info[0]


def test_invented_button_is_reported(tmp_path):
    row = GOOD_ROW.replace("«Выполнить выгрузку за период»", "«Отправить всё в Чикаго»")
    _, warns, _ = _run(tmp_path, _doc([row]))
    assert any("«Отправить всё в Чикаго»" in w and "выдумано" in w for w in warns)


def test_name_present_only_in_tz_is_distinguished(tmp_path):
    row = GOOD_ROW.replace("«Выполнить выгрузку за период»", "«Только в ТЗ»")
    _, warns, _ = _run(tmp_path, _doc([row]))
    assert any("есть только в ТЗ" in w for w in warns)


def test_blank_line_inside_table_is_error(tmp_path):
    doc = _doc([GOOD_ROW, "", GOOD_ROW.replace("| 1 |", "| 2 |")])
    errors, _, _ = _run(tmp_path, doc)
    assert any("пустая строка внутри таблицы" in e for e in errors)


def test_undefined_code_is_error_and_unused_is_warning(tmp_path):
    row = GOOD_ROW.replace("| В1 | Б1 |", "| В9 | Б1 |")
    errors, warns, _ = _run(tmp_path, _doc([row]))
    assert any("код В9" in e for e in errors)
    assert any("В1" in w and "не используется" in w for w in warns)


def test_mixed_script_word_is_error(tmp_path):
    row = GOOD_ROW.replace("файл в каталоге", "остатки на Cadaждый день")
    errors, _, _ = _run(tmp_path, _doc([row]))
    assert any("Cadaждый" in e for e in errors)


def test_missing_required_column_is_error(tmp_path):
    doc = _doc([GOOD_ROW]).replace("| Где смотреть результат |", "| Итог |")
    errors, _, _ = _run(tmp_path, doc)
    assert any("нет столбцов" in e and "Где смотреть" in e for e in errors)


def test_wrong_column_count_is_error(tmp_path):
    errors, _, _ = _run(tmp_path, _doc([GOOD_ROW + " лишнее |"]))
    assert any("столбцов" in e for e in errors)


def test_unknown_identifier_in_code_column_is_warned(tmp_path):
    row = GOOD_ROW.replace("`ЧикагоВыгрузка.ВыполнитьВыгрузкуЗаПериод`", "`Менеджер.СформироватьВсёЗаВсёВремя`")
    _, warns, _ = _run(tmp_path, _doc([row]))
    assert any("СформироватьВсёЗаВсёВремя" in w and "не найден" in w for w in warns)


def test_tz_requirement_without_reference_is_warned(tmp_path):
    _, warns, _ = _run(tmp_path, _doc([GOOD_ROW]))
    assert any("требования ТЗ без упоминания" in w and "2 (" in w for w in warns)
    assert not any(w.startswith("требования ТЗ без упоминания") and "1 («" in w for w in warns)


def test_missing_matrix_table_is_error(tmp_path):
    plan = tmp_path / "NAVIGATOR.md"
    plan.write_text("# Навигатор\n\nТекст без таблиц.\n", encoding="utf-8")
    errors, _, _ = N.check(plan, None, None)
    assert any("не найдена таблица матрицы" in e for e in errors)


def test_main_exit_codes_and_utf16_context(tmp_path, capsys):
    plan = tmp_path / "NAVIGATOR.md"
    plan.write_text(_doc([GOOD_ROW.replace("`ЧикагоВыгрузка.", "`")]), encoding="utf-8")
    ctx = tmp_path / "context.md"
    ctx.write_bytes(b"\xff\xfe" + CONTEXT.encode("utf-16-le"))
    assert N.main([str(plan), "--context", str(ctx), "--tz", str(tmp_path / "нет.md")]) == 0
    plan.write_text(_doc([GOOD_ROW, "", GOOD_ROW]), encoding="utf-8")
    assert N.main([str(plan), "--context", str(ctx)]) == 1
    assert N.main([str(tmp_path / "нет.md")]) == 1


def test_example_file_is_structurally_valid_without_context():
    errors, warns, _ = N.check(HERE / "NAVIGATOR_EXAMPLE.md", None, None)
    assert errors == [], errors


def test_tables_without_outer_pipes_are_recognised(tmp_path):
    body = ("# Навигатор\n\n## 0\nКод | Точка входа | Как открыть | Основание\n--- | --- | --- | ---\n"
            "В1 | Форма | Команда «Выполнить выгрузку за период» | сводка\n\n## 1\n"
            "Код | Условие | Как подготовить | Ветка\n--- | --- | --- | ---\nБ1 | Настройки | создать | продолжение\n\n"
            "## 2\n№ | Пункт ТЗ | Точка входа | Условия в базе | Действие в интерфейсе | Где смотреть результат | Опора в коде\n"
            "--- | --- | --- | --- | --- | --- | ---\n"
            "1 | п.1 выгрузка | В1 | Б1 | 1) нажать «Выполнить выгрузку за период» | файл | `Менеджер.ВыполнитьВыгрузкуЗаПериод`\n")
    errors, warns, info = _run(tmp_path, body)
    assert errors == [], errors
    assert "строк матрицы: 1" in info[0]


def test_blank_line_inside_pipeless_table_is_error(tmp_path):
    body = ("# Навигатор\n\n## 2\n№ | Пункт ТЗ | Точка входа | Условия в базе | Действие в интерфейсе | Где смотреть результат | Опора в коде\n"
            "--- | --- | --- | --- | --- | --- | ---\n1 | п.1 | В1 | Б1 | а | б | в\n\n2 | п.2 | В1 | Б1 | а | б | в\n")
    errors, _, _ = _run(tmp_path, body)
    assert any("пустая строка внутри таблицы" in e for e in errors)


def test_markdown_less_text_and_foreign_script_are_errors(tmp_path):
    plain = "\n".join(["Строка без разметки"] * 25)
    errors, _, _ = _run(tmp_path, plain)
    assert any("нет разметки Markdown" in e for e in errors)
    errors, _, _ = _run(tmp_path, _doc([GOOD_ROW.replace("файл в каталоге", "файл 回 каталог")]))
    assert any("чужой письменности" in e for e in errors)


def test_technical_mixed_script_names_are_allowed(tmp_path):
    row = GOOD_ROW.replace("файл в каталоге", "в запросе ЕСТЬNULL и HTTPСоединение, но не Cadaждый")
    errors, _, _ = _run(tmp_path, _doc([row]))
    assert any("Cadaждый" in e for e in errors)
    assert not any("ЕСТЬNULL" in e or "HTTPСоединение" in e for e in errors)
