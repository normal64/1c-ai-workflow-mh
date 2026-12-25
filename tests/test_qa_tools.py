"""Тесты QA-харнесса на реальном формате отчёта сравнения 1С (UTF-16, табы, маркеры без пробела).

Запуск:  python -m pytest tests -q
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import parser_1c as P  # noqa: E402
import qa_tools as Q  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _module(total: int, chunks: dict[int, list[str]]) -> str:
    lines = [f"// заполнитель {i}" for i in range(1, total + 1)]
    for start, body in chunks.items():
        for k, ln in enumerate(body):
            lines[start - 1 + k] = ln
    return "\n".join(lines) + "\n"


def _q(code: str) -> str:
    """Строка кода в формате отчёта: в кавычках, отступ — символ «·»."""
    return '"' + code.replace(" ", "·", 0) + '"'


DIFF = "\r\n".join([
    "",
    "\t***- Объект изменен",
    "\t-->- Объект присутствует только в первой конфигурации",
    "\t<---- Объект присутствует только во второй конфигурации",
    "",
    "\t- ***Конфигурация.Тест",
    "\t\t- ***Подсистема.Продажи",
    "\t\t\t- ***Командный интерфейс",
    "\t\t\t\t- ***Видимость команд",
    "\t\t\t\t\t- <--Команда - Выгрузка данных",
    "\t\t- ***Роль.Админ",
    "\t\t\t- ***Объекты",
    "\t\t\t\t- <--Объект - Настройки",
    "\t\t- <--Роль.Р_Просмотр_А",
    "\t\t- <--Роль.Р_Просмотр_Б",
    "\t\t- <--Роль.Р_Просмотр_В",
    "\t\t- ***ОбщийМодуль.РегЗадания",
    "\t\t\t- Модуль - Различаются значения",
    "\t\t\t\tОбъект присутствует только во второй конфигурации: 3 - 13",
    '\t\t\t\t"#Область Выгрузка"',
    '\t\t\t\t""',
    '\t\t\t\t"Процедура ВыгрузитьДвижения(Настройки) Экспорт"',
    '\t\t\t\t"·"',
    '\t\t\t\t"·Период = Новый СтандартныйПериод;"',
    '\t\t\t\t"·Выгрузить(Настройки, Период,, Ложь);"',
    '\t\t\t\t"КонецПроцедуры"',
    '\t\t\t\t""',
    '\t\t\t\t"#КонецОбласти"',
    '\t\t\t\t""',
    '\t\t\t\t"// конец"',
    '\t\t\t\t""',
    "\t\t- <--Отчет.ПланФакт",
    "\t\t\t- <--Отчет.ПланФакт.Макет.ОсновнаяСхемаКомпоновкиДанных",
    "\t\t- <--РегистрСведений.ПланКонтр",
    "\t\t- <--Справочник.Настройки",
    "\t\t\t- <--Справочник.Настройки.Реквизит.Сервер",
    "\t\t\t- <--Справочник.Настройки.Реквизит.Порт",
    "\t\t\t- <--Справочник.Настройки.ТабличнаяЧасть.Бренды",
    "\t\t- ***Документ.Док",
    "\t\t\t- <--Модуль объекта",
    "\t\t\t- ***Документ.Док.Форма.Ф",
    "\t\t\t\t- Модуль формы - Различаются значения (ещё текст)",
    "\t\t\t\t\tИзменено: 2 - 2",
    "\t\t\t\t\t< Перем Старый;",
    '\t\t\t\t\t> "Перем ФлагБрак;"',
    "\t\t\t\t\tИзменено: 7 - 7",
    "\t\t\t\t\t< ФлагБрак = Ложь;",
    '\t\t\t\t\t> "ФлагБрак = Истина;"',
    "\t\t\t\t\tИзменено: 780 - 780",
    "\t\t\t\t\t< ФлагБрак = Истина;",
    '\t\t\t\t\t> "ФлагБрак = Ложь;"',
    "\t\t\t\t\tОбъект присутствует только в первой конфигурации: 520 - 522",
    '\t\t\t\t\t"Процедура РасчетМаржи(Строка)"',
    '\t\t\t\t\t"·Строка.Маржа = 1;"',
    '\t\t\t\t\t"КонецПроцедуры"',
    "",
]) + "\r\n"

FORM_XML = """<Form xmlns:v8="http://v8.1c.ru/8.1/data/core"><Events><Event name="BeforeWrite">ПередЗаписью</Event></Events>
<ChildItems>
<CheckBoxField name="Флаг"><Title><v8:item><v8:lang>ru</v8:lang><v8:content>Исключить брак</v8:content></v8:item></Title><DataPath>ФлагБрак</DataPath><Events><Event name="OnChange">ПриИзмененииФлага</Event></Events></CheckBoxField>
<InputField name="ПолеСклад"><Title><v8:item><v8:lang>ru</v8:lang><v8:content>Склад</v8:content></v8:item></Title><DataPath>Склад</DataPath></InputField>
<Button name="Кн"><CommandName>Form.Command.Сформировать</CommandName></Button>
</ChildItems>
<Commands><Command name="Сформировать"><Title><v8:item><v8:lang>ru</v8:lang><v8:content>Сформировать</v8:content></v8:item></Title><Action>СформироватьОстатки</Action></Command>
<Command name="Скрытая"><Title><v8:item><v8:lang>ru</v8:lang><v8:content>Скрытая</v8:content></v8:item></Title><Action>СкрытоеДействие</Action></Command></Commands></Form>"""


@pytest.fixture()
def project(tmp_path, monkeypatch):
    cfg = tmp_path / "config-dump"
    inp = tmp_path / "input"
    inp.mkdir()
    (inp / "diff.txt").write_bytes(b"\xff\xfe" + DIFF.encode("utf-16-le"))

    # общий модуль, 40 строк: строки 3..13 — новый код, прочее — заполнитель
    reg = [
        "#Область Выгрузка", "", "Процедура ВыгрузитьДвижения(Настройки) Экспорт", " ",
        " Период = Новый СтандартныйПериод;", " Выгрузить(Настройки, Период,, Ложь);", "КонецПроцедуры", "",
        "#КонецОбласти", "", "// конец",
    ]
    _write(cfg / "CommonModules/РегЗадания/Ext/Module.bsl", _module(40, {3: reg}))
    _write(cfg / "ScheduledJobs/Движения.xml",
           "<MetaDataObject><ScheduledJob><Properties><MethodName>CommonModule.РегЗадания.ВыгрузитьДвижения</MethodName></Properties></ScheduledJob></MetaDataObject>")

    # новый объектный модуль документа (в существующем объекте)
    _write(cfg / "Documents/Док/Ext/ObjectModule.bsl", "Процедура ПередЗаписью(Отказ)\n    Если Не ЗначениеЗаполнено(Склад) Тогда\n        Отказ = Истина;\n    КонецЕсли;\nКонецПроцедуры\n")
    _write(cfg / "Documents/Док.xml", '<MetaDataObject xmlns:v8="x"><Document><Properties><Name>Док</Name><Synonym><v8:item><v8:content>Док</v8:content></v8:item></Synonym></Properties></Document></MetaDataObject>')
    _write(cfg / "Documents/Док/Forms/Ф/Ext/Form.xml", FORM_XML)

    _write(cfg / "CommonModules/Утилиты/Ext/Module.bsl", "Функция Округлить(Знач Х) Экспорт\n    Возврат Окр(Х, 2);\nКонецФункции\n")
    _write(cfg / "CommonModules/Глоб.xml", "<MetaDataObject><CommonModule><Properties><Name>Глоб</Name><Global>true</Global></Properties></CommonModule></MetaDataObject>")
    _write(cfg / "CommonModules/Глоб/Ext/Module.bsl", "Процедура ГлобальнаяПроцедура() Экспорт\nКонецПроцедуры\n")

    # модуль формы 800 строк: Перем на стр.2, инициализация на стр.780, процедуры по середине, ПриИзмененииФлага на 5–8
    body = {
        2: ["Перем ФлагБрак;"],
        5: ["&НаКлиенте", "Процедура ПриИзмененииФлага(Элемент)", "    ФлагБрак = Утилиты.Округлить(1);", "КонецПроцедуры"],
        10: ["&НаСервере", "Процедура РасчётЦены()", "КонецПроцедуры"],
        12: ["Процедура Служебная()", "    РасчетМаржи(Неопределено);", "КонецПроцедуры"],
        20: ["Асинх Процедура Фоновая() Экспорт", "КонецПроцедуры"],
        30: ["&НаСервере", "Процедура СформироватьОстатки()", "    Элементы.ПолеСклад.УстановитьДействие(\"ПриИзменении\", \"Подключаемый_СкладПриИзменении\");",
             "    // Элементы.ПолеСтарое.УстановитьДействие(\"ПриИзменении\", \"Подключаемый_Старое\");", "КонецПроцедуры"],
        40: ["Процедура ПОДКЛЮЧАЕМЫЙ_СкладПриИзменении(Элемент)", "КонецПроцедуры"],
        780: ["ФлагБрак = Ложь;"],
    }
    _write(cfg / "Documents/Док/Forms/Ф/Ext/Form/Module.bsl", _module(800, body))

    ns = ('xmlns="http://v8.1c.ru/8.3/MDClasses" xmlns:v8="http://v8.1c.ru/8.1/data/core" '
          'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"')
    _write(cfg / "InformationRegisters/ПланКонтр.xml", f"""<MetaDataObject {ns}><InformationRegister uuid="1"><Properties>
<Name>ПланКонтр</Name><InformationRegisterPeriodicity>Month</InformationRegisterPeriodicity><WriteMode>RecorderSubordinate</WriteMode>
<EnableTotalsSliceLast>true</EnableTotalsSliceLast></Properties><ChildObjects>
<Dimension uuid="2"><Properties><Name>Контрагент</Name><Type><v8:Type>cfg:CatalogRef.Контрагенты</v8:Type></Type><Indexing>Index</Indexing></Properties></Dimension>
<Resource uuid="3"><Properties><Name>Сумма</Name><Type><v8:Type>xs:decimal</v8:Type><v8:NumberQualifiers><v8:Digits>15</v8:Digits>
<v8:FractionDigits>2</v8:FractionDigits><v8:AllowedSign>Nonnegative</v8:AllowedSign></v8:NumberQualifiers></Type></Properties></Resource>
</ChildObjects></InformationRegister></MetaDataObject>""")
    _write(cfg / "Reports/ПланФакт.xml", f"""<MetaDataObject {ns}><Report uuid="4"><Properties><Name>ПланФакт</Name></Properties><ChildObjects>
<Template>ОсновнаяСхемаКомпоновкиДанных</Template><Template>Печать</Template><Command uuid="5"><Properties><Name>Открыть</Name></Properties></Command></ChildObjects></Report></MetaDataObject>""")
    _write(cfg / "Reports/ПланФакт/Templates/ОсновнаяСхемаКомпоновкиДанных/Ext/Template.xml", """<DataCompositionSchema xmlns="http://v8.1c.ru/8.1/data-composition-system/schema"
 xmlns:dcscor="http://v8.1c.ru/8.1/data-composition-system/core" xmlns:xs="http://www.w3.org/2001/XMLSchema"
 xmlns:dcsset="http://v8.1c.ru/8.1/data-composition-system/settings" xmlns:v8="http://v8.1c.ru/8.1/data/core" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dataSource><name>ИсточникДанных1</name></dataSource>
<dataSet xsi:type="DataSetQuery"><name>План</name>
<field xsi:type="DataSetFieldField"><dataPath>Контрагент</dataPath><field>Контрагент</field><title><v8:item><v8:lang>ru</v8:lang><v8:content>Клиент</v8:content></v8:item></title></field>
<dataSource>ИсточникДанных1</dataSource>
<query>ВЫБРАТЬ
    План.Контрагент КАК Контрагент,
    План.Сумма КАК План
ИЗ
    РегистрСведений.ПланКонтр КАК План</query></dataSet>
<dataSetLink><sourceDataSet>План</sourceDataSet><destinationDataSet>Факт</destinationDataSet><sourceExpression>Контрагент</sourceExpression><destinationExpression>Контрагент</destinationExpression></dataSetLink>
<calculatedField><dataPath>ПроцентВыполнения</dataPath><expression>Факт / План * 100</expression></calculatedField>
<totalField><dataPath>План</dataPath><expression>Сумма(План)</expression></totalField>
<parameter><name>НачалоПериода</name><title><v8:item><v8:lang>ru</v8:lang><v8:content>Начало периода</v8:content></v8:item></title></parameter>
<settingsVariant><dcsset:name>Основной</dcsset:name>
<dcsset:presentation xsi:type="v8:LocalStringType"><v8:item><v8:lang>ru</v8:lang><v8:content>Основной вариант</v8:content></v8:item></dcsset:presentation>
<dcsset:settings><dcsset:selection><dcsset:item xsi:type="dcsset:SelectedItemField"><dcsset:field>Контрагент</dcsset:field></dcsset:item></dcsset:selection>
<dcsset:filter><dcsset:item xsi:type="dcsset:FilterItemComparison"><dcsset:left xsi:type="dcscor:Field">Отдел</dcsset:left><dcsset:comparisonType>Equal</dcsset:comparisonType><dcsset:right xsi:type="xs:string">Продажи</dcsset:right></dcsset:item></dcsset:filter>
<dcsset:dataParameters><dcscor:item xsi:type="dcsset:SettingsParameterValue"><dcscor:use>false</dcscor:use><dcscor:parameter>НачалоПериода</dcscor:parameter><dcscor:value xsi:nil="true"/><dcsset:userSettingID>abc</dcsset:userSettingID></dcscor:item></dcsset:dataParameters>
<dcsset:order><dcsset:item xsi:type="dcsset:OrderItemField"><dcsset:field>Контрагент</dcsset:field><dcsset:orderType>Desc</dcsset:orderType></dcsset:item></dcsset:order>
<dcsset:conditionalAppearance><dcsset:item><dcsset:selection><dcsset:item><dcsset:field>План</dcsset:field></dcsset:item></dcsset:selection><dcsset:filter><dcsset:item xsi:type="dcsset:FilterItemComparison"><dcsset:left xsi:type="dcscor:Field">ПроцентВыполнения</dcsset:left><dcsset:comparisonType>Less</dcsset:comparisonType><dcsset:right xsi:type="xs:decimal">100</dcsset:right></dcsset:item></dcsset:filter><dcsset:appearance><dcscor:item xsi:type="dcsset:SettingsParameterValue"><dcscor:parameter>BackColor</dcscor:parameter><dcscor:value>#FF0000</dcscor:value></dcscor:item></dcsset:appearance></dcsset:item></dcsset:conditionalAppearance>
<dcsset:item xsi:type="dcsset:StructureItemGroup"><dcsset:groupItems><dcsset:item xsi:type="dcsset:GroupItemField"><dcsset:field>Отдел</dcsset:field></dcsset:item></dcsset:groupItems>
<dcsset:item xsi:type="dcsset:StructureItemGroup"><dcsset:groupItems><dcsset:item xsi:type="dcsset:GroupItemField"><dcsset:field>Контрагент</dcsset:field></dcsset:item></dcsset:groupItems></dcsset:item>
</dcsset:item></dcsset:settings></settingsVariant></DataCompositionSchema>""")
    _write(cfg / "Reports/ПланФакт/Templates/Печать/Ext/Template.xml", """<document xmlns="http://v8.1c.ru/8.2/data/spreadsheet" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<namedItem xsi:type="NamedItemCells"><name>Шапка</name></namedItem><namedItem xsi:type="NamedItemCells"><name>Строка</name></namedItem></document>""")

    _write(cfg / "Reports/ПланФакт/Ext/Help/ru.html", "<html><body><h1>План-факт</h1><p>Отчёт показывает выполнение плана по клиентам.</p></body></html>")
    _write(cfg / "Roles/Р_Просмотр_А/Ext/Rights.xml", """<Rights xmlns="http://v8.1c.ru/8.2/roles"><setForNewObjects>false</setForNewObjects>
<object><name>Report.ПланФакт</name><right><name>Use</name><value>true</value></right><right><name>View</name><value>true</value></right></object>
<object><name>InformationRegister.ПланКонтр</name><right><name>Read</name><value>true</value></right><right><name>Update</name><value>false</value></right></object>
<object><name>Catalog.Скрытый</name><right><name>Read</name><value>false</value></right></object></Rights>""")

    monkeypatch.setattr(Q, "BASE_DIR", tmp_path)
    monkeypatch.setattr(Q, "CONFIG_DIR", cfg)
    monkeypatch.setattr(Q, "DIFF_TXT", inp / "diff.txt")
    monkeypatch.setattr(Q, "DIFF_GIT", inp / "config.diff")
    monkeypatch.setattr(Q, "TZ_MD", inp / "tz.md")
    monkeypatch.setattr(Q, "PLAN_MD", tmp_path / "TEST_PLAN.md")
    monkeypatch.setattr(Q, "CONTEXT_MD", tmp_path / "context.md")
    monkeypatch.setattr(Q, "CLARIFICATIONS_MD", inp / "clarifications.md")
    P._LINES_CACHE.clear()
    P._TEXT_CACHE.clear()
    P._BSL_FILES_CACHE.clear()
    return tmp_path


def _run(capsys, *argv):
    monkey_argv = ["qa_tools.py", *argv]
    old = sys.argv
    sys.argv = monkey_argv
    try:
        try:
            Q.main()
            code = 0
        except SystemExit as e:
            code = int(e.code or 0)
    finally:
        sys.argv = old
    return capsys.readouterr().out, code


# ------------------------------------------------------------------ парсер diff, реальный формат

def test_parse_diff_modules_and_markers(project):
    data, meta, deleted = P.parse_diff(project / "input" / "diff.txt", project / "config-dump")
    assert data["Documents/Док/Ext/ObjectModule.bsl"] == [-1], "«- <--Модуль объекта» (без пробела) = новый модуль"
    assert "CommonModules/РегЗадания/Ext/Module.bsl" in data
    form = data["Documents/Док/Forms/Ф/Ext/Form/Module.bsl"]
    assert {2, 7, 780}.issubset(form), "строка «Модуль формы - Различаются значения (ещё текст)» не должна теряться"
    assert any("РасчетМаржи" in b for b in deleted["Documents/Док/Forms/Ф/Ext/Form/Module.bsl"])


def test_new_object_children_are_collapsed_and_fallback_is_reported(project):
    _, meta, _ = P.parse_diff(project / "input" / "diff.txt", project / "config-dump")
    joined = "\n".join(meta)
    assert "Справочник.Настройки.Реквизит.Сервер" not in joined, "реквизиты нового объекта не перечисляются по одному"
    assert "Новый объект метаданных: `Справочник.Настройки`" in joined
    assert "Команда - Выгрузка данных" in joined, "изменения командного интерфейса не должны теряться молча"
    compact = Q._compact_meta(meta)
    assert any(c.startswith("Новые объекты «Роль» (3)") for c in compact)


def test_no_false_orphan_block_for_region_directives(project):
    cfg = project / "config-dump"
    data, _, _ = P.parse_diff(project / "input" / "diff.txt", cfg)
    procs = P.extract_affected_procedures(cfg / "CommonModules/РегЗадания/Ext/Module.bsl",
                                          data["CommonModules/РегЗадания/Ext/Module.bsl"])
    assert [p["name"] for p in procs] == ["ВыгрузитьДвижения"], "#Область/#КонецОбласти/пустые строки — не «код вне процедур»"


def test_orphan_blocks_are_clustered(project):
    cfg = project / "config-dump"
    data, _, _ = P.parse_diff(project / "input" / "diff.txt", cfg)
    rel = "Documents/Док/Forms/Ф/Ext/Form/Module.bsl"
    procs = P.extract_affected_procedures(cfg / rel, data[rel])
    orphans = [p for p in procs if p["name"].startswith("МодульВнеПроцедур")]
    assert len(orphans) == 2, "Перем на стр.2 и инициализация на стр.780 — две отдельные группы"
    assert all(p["end"] - p["start"] < 80 for p in orphans), "блок не должен растягиваться на весь модуль"


def test_names_with_yo_and_async(project):
    lines = P.split_lines((project / "config-dump/Documents/Док/Forms/Ф/Ext/Form/Module.bsl").read_text(encoding="utf-8"))
    toc = {t["name"]: t for t in P.list_procedures(lines)}
    assert "РасчётЦены" in toc, "имена с «ё» должны распознаваться"
    assert toc["Фоновая"]["is_export"] and "Фоновая" in toc


# ------------------------------------------------------------------ метаданные и привязки

def test_bindings_only_for_form_module_and_case_insensitive(project):
    cfg = project / "config-dump"
    form_meta = P.parse_object_metadata("Documents/Док/Forms/Ф/Ext/Form/Module.bsl", cfg)
    b = form_meta["proc_ui_bindings"]
    assert "исключить брак" in " ".join(b["приизмененииф лага".replace(" ", "")]).lower()
    assert any("Склад" in x and "ПолеСклад" in x for x in b["подключаемый_складприизменении"]), "программная привязка должна называть элемент"
    assert "подключаемый_старое" not in b, "закомментированный УстановитьДействие игнорируется"
    assert any("не размещена" in x for x in b["скрытоедействие"]), "команда без кнопки тоже привязка"

    obj_meta = P.parse_object_metadata("Documents/Док/Ext/ObjectModule.bsl", cfg)
    assert obj_meta["proc_ui_bindings"] == {}, "ПередЗаписью объекта не должна получать привязку события формы"


def test_validation_checks_are_merged_capped_and_scoped(project):
    cfg = project / "config-dump"
    body = ["Процедура ОбработкаПроверкиЗаполнения(Отказ, ПроверяемыеРеквизиты)"]
    for i in range(40):
        body += [f"    Если Не ЗначениеЗаполнено(Поле{i}) Тогда",
                 f'        ОбщегоНазначения.СообщитьПользователю("Заполните {i}",,,, Отказ);',
                 "        Отказ = Истина;", "    КонецЕсли;"]
    body += ["КонецПроцедуры", "Процедура Служебная()", "    СообщитьПользователю(\"шум\");", "КонецПроцедуры"]
    _write(cfg / "Documents/Док/Ext/ObjectModule.bsl", "\n".join(body) + "\n")
    P._LINES_CACHE.clear()
    meta = P.parse_object_metadata("Documents/Док/Ext/ObjectModule.bsl", cfg)
    assert meta["validation_total"] == 40, "пара СообщитьПользователю + Отказ = Истина — одна проверка"
    assert len(meta["validation_checks"]) == P.MAX_VALIDATION_CHECKS
    assert all("Служебная" not in c for c in meta["validation_checks"])


def test_meta_find(project, capsys):
    out, _ = _run(capsys, "meta", "Documents/Док/Forms/Ф/Ext/Form/Module.bsl", "--find", "брак")
    assert "Исключить брак" in out and "ПолеСклад" not in out


# ------------------------------------------------------------------ inspect / callers

def test_inspect_callers_scheduled_job_and_no_stale_wording(project, capsys):
    out, _ = _run(capsys, "inspect", "CommonModules/РегЗадания/Ext/Module.bsl")
    assert "Регламентное задание" in out and "ScheduledJobs/Движения.xml" in out
    assert "МодульВнеПроцедур" not in out


def test_inspect_deleted_procedure_with_dangling_call(project, capsys):
    out, _ = _run(capsys, "inspect", "Documents/Док/Forms/Ф/Ext/Form/Module.bsl")
    assert "Удалённые процедуры: `РасчетМаржи`" in out
    assert "ВНИМАНИЕ" in out and "РасчетМаржи(Неопределено)" in out, "остался вызов удалённой процедуры"
    assert "← событие «ПриИзменении» элемента «Исключить брак»" in out


def test_inspect_new_module_has_toc_and_not_whole_code_as_proc(project, capsys):
    out, _ = _run(capsys, "inspect", "Documents/Док/Ext/ObjectModule.bsl")
    assert "Оглавление нового модуля" in out and "`ПередЗаписью` [локальная]" in out


def test_inspect_respects_max_lines(project, capsys):
    out, _ = _run(capsys, "inspect", "Documents/Док/Forms/Ф/Ext/Form/Module.bsl", "--max-lines", "5")
    assert "усечено" in out or "лимит 5 строк" in out


def test_read_proc_of_deleted_gives_hint(project, capsys):
    out, _ = _run(capsys, "read-proc", "Documents/Док/Forms/Ф/Ext/Form/Module.bsl", "РасчетМаржи")
    assert "ERROR" in out and "блоке «Было»" in out


def test_summary_lists_new_modules_and_deleted_only(project, capsys):
    out, _ = _run(capsys, "summary")
    assert "новый модуль" in out and "Новые объекты «Роль» (3)" in out


# ------------------------------------------------------------------ diff-raw

def test_diff_raw_breadcrumb_and_skip(project, capsys):
    out, _ = _run(capsys, "diff-raw", "РасчетМаржи", "--context", "3")
    assert "# путь:" in out and "Модуль формы" in out
    out2, _ = _run(capsys, "diff-raw", "РасчетМаржи", "--skip", "5")
    assert "ничего не осталось" in out2


# ------------------------------------------------------------------ lint-plan

GOOD_PLAN = """# 1. Сводка

## 1.1 Резюме
Текст.

## 1.2 Дефекты

| ID | Суть |
| --- | --- |
| Д1 | Проблема в `ВыгрузитьДвижения` |
| Д2 | Другая проблема |

## 1.3 Трассировка
Текст.

# 2. Подготовка
# 3. Чек-лист

| ID | Сценарий | Ожидаемый результат |
| --- | --- | --- |
| 1 | Запись (Д1) | Запись выполняется (Д2) |

# 4. Регрессия
# 5. Негативные
"""


def test_lint_plan_ok(project, capsys):
    (project / "TEST_PLAN.md").write_text(GOOD_PLAN, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 0, out


def test_lint_plan_finds_defects(project, capsys):
    bad = GOOD_PLAN.replace("| Д1 | Проблема в `ВыгрузитьДвижения` |\n", "| Д1 | Проблема в `ВыгрузитьДвижения` |\n\n")
    bad = bad.replace("Запись выполняется (Д2)", "Запись выполняется; процедура ВыгрузитьДвижения(Настройки) отработала, стр. 15")
    bad += "\nОстатки на Cada день и Administración.\n<!-- SECTION_3 -->\n"
    (project / "TEST_PLAN.md").write_text(bad, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 1
    assert "пустая строка внутри таблицы" in out
    assert "диакритикой" in out
    assert "SECTION_N" in out
    assert "в «Ожидаемом результате»" in out


def test_lint_plan_numbering_gap(project, capsys):
    plan = GOOD_PLAN.replace("| Д2 | Другая проблема |", "| Д2 | (1) первое (3) третье |")
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "с пропусками" in out


# ------------------------------------------------------------------ lint-plan: уровни заголовков и известные имена

def test_lint_plan_accepts_any_heading_level(project, capsys):
    plan = GOOD_PLAN.replace("# 1. Сводка", "## 1. Сводка").replace("## 1.1 Резюме", "### 1.1 Резюме") \
                    .replace("## 1.2 Дефекты", "### 1.2 Дефекты").replace("## 1.3 Трассировка", "### 1.3 Трассировка")
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert "нет обязательного заголовка" not in out, out


def test_lint_plan_does_not_flag_standard_and_metadata_names(project, capsys):
    plan = GOOD_PLAN + "\nСм. `ОбработкаПроведения`, `ПриЗаписи` и справочник `Док`.\n"
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "ОбработкаПроведения" not in out and "ПриЗаписи" not in out


def test_lint_plan_flags_invented_identifier_and_missing_status(project, capsys):
    plan = GOOD_PLAN.replace("| ID | Суть |\n| --- | --- |", "| ID | Модуль | Суть проблемы | Где в ТЗ |\n| --- | --- | --- | --- |") \
                    .replace("| Д1 | Проблема в `ВыгрузитьДвижения` |", "| Д1 | м | Проблема в `ВыгрузитьДвиженияДляЧикаго`, ДатаОконцания | ТЗ |") \
                    .replace("| Д2 | Другая проблема |", "| Д2 | м | другая | ТЗ |")
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "нет колонки «Статус»" in out
    assert "ВыгрузитьДвиженияДляЧикаго" in out, "имя, которого нет ни в diff, ни в модулях, должно попасть в предупреждения"


# ------------------------------------------------------------------ resolve

def test_resolve_form_builtin_is_not_a_defect(project, capsys):
    out, _ = _run(capsys, "resolve", "Documents/Док/Forms/Ф/Ext/Form/Module.bsl", "ПроверитьЗаполнение")
    assert "Встроенный метод формы" in out and "не дефект" in out


def test_resolve_local_global_and_missing(project, capsys):
    rel = "Documents/Док/Forms/Ф/Ext/Form/Module.bsl"
    out, _ = _run(capsys, "resolve", rel, "РасчётЦены")
    assert "Определена в этом модуле" in out
    out, _ = _run(capsys, "resolve", rel, "ГлобальнаяПроцедура")
    assert "глобальном общем модуле `Глоб`" in out
    out, _ = _run(capsys, "resolve", rel, "НесуществующаяПроцедура")
    assert "определения нет" in out and "Не заявляйте дефект" in out


# ------------------------------------------------------------------ bundle

def test_bundle_has_full_code_and_dependencies(project, capsys):
    out, code = _run(capsys, "bundle")
    assert code == 0
    assert "# МОДУЛЬ `Documents/Док/Forms/Ф/Ext/Form/Module.bsl`" in out
    assert "ЗАВИСИМОСТИ" in out and "`Утилиты.Округлить`" in out and "Возврат Окр(Х, 2);" in out
    assert "Удалённые процедуры: `РасчетМаржи`" in out


# ------------------------------------------------------------------ привязка аргументов, префикс менеджера, маркеры

def test_bind_call_uses_defaults_for_skipped_arguments():
    lines = [
        "Процедура Выгрузить(Знач А, Знач Б = Истина, Знач В = Истина) Экспорт",
        "КонецПроцедуры",
        "    Модуль.Выгрузить(Х, , Ложь);",
        "    Модуль.Выгрузить(Х, Ложь);",
        "    Модуль.Выгрузить(",
        "        Х, // комментарий (со скобкой",
        '        ?(Да, "а,б", Нет));',
    ]
    sig = P.parse_signature(lines, "Выгрузить")
    assert [p["default"] for p in sig] == [None, "Истина", "Истина"]
    bound, _ = P.bind_call(sig, P.call_args_at(lines, 3, "Выгрузить"))
    assert bound[1].startswith("Б = Истина (пропущен") and bound[2] == "В = Ложь"
    bound, _ = P.bind_call(sig, P.call_args_at(lines, 4, "Выгрузить"))
    assert bound[1] == "Б = Ложь" and "не передан" in bound[2]
    args = P.call_args_at(lines, 5, "Выгрузить")
    assert len(args) == 2 and args[1].startswith("?(Да")


def test_callers_prints_argument_binding(project, capsys):
    cfg = project / "config-dump"
    _write(cfg / "CommonModules/Сервис/Ext/Module.bsl",
           "Процедура Выгрузить(Знач Настройки, Знач Документы = Истина, Знач Справочники = Истина) Экспорт\nКонецПроцедуры\n")
    _write(cfg / "CommonModules/Задания/Ext/Module.bsl",
           "Процедура А()\n    Сервис.Выгрузить(Н, ,Ложь);\nКонецПроцедуры\n")
    P._BSL_FILES_CACHE.clear()
    out, _ = _run(capsys, "callers", "CommonModules/Сервис/Ext/Module.bsl", "Выгрузить")
    assert "Документы = Истина (пропущен → значение по умолчанию)" in out and "Справочники = Ложь" in out


def test_manager_exports_are_searched_with_qualified_prefix(project, capsys):
    cfg = project / "config-dump"
    _write(cfg / "DataProcessors/Обр/Ext/ManagerModule.bsl", "Функция Данные(Знач П) Экспорт\nКонецФункции\n")
    _write(cfg / "DataProcessors/Обр/Forms/Ф/Ext/Form/Module.bsl",
           "Функция Данные()\nКонецФункции\nПроцедура Б()\n    Т = Данные();\nКонецПроцедуры\n")
    _write(cfg / "CommonModules/Вызов/Ext/Module.bsl", "Процедура В()\n    Т = Обработки.Обр.Данные(1);\nКонецПроцедуры\n")
    P._BSL_FILES_CACHE.clear()
    out, _ = _run(capsys, "callers", "DataProcessors/Обр/Ext/ManagerModule.bsl", "Данные")
    assert "CommonModules/Вызов/Ext/Module.bsl:2" in out
    assert "Forms/Ф/Ext/Form/Module.bsl" not in out, "одноимённая локальная процедура формы — не вызов менеджера"


def test_lint_plan_ignores_marker_mentions_in_text(project, capsys):
    plan = GOOD_PLAN + (
        "\n## Саморевизия QA-аудитора\n"
        "Маркеры `<!-- SECTION_N -->` и `<!-- AUDIT_SECTION -->` удалены; в конце стоит `<!-- END_OF_REPORT -->`.\n\n"
        "<!-- END_OF_REPORT -->\n"
    )
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "остались маркеры" not in out and "встречается" not in out and "не удалён" not in out, out


def test_lint_plan_flags_standalone_markers(project, capsys):
    plan = GOOD_PLAN + "\n<!-- SECTION_3 -->\n"
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 1 and "остались маркеры" in out


def test_lint_plan_warns_when_traceability_matrix_is_missing(project, capsys):
    (project / "TEST_PLAN.md").write_text(GOOD_PLAN, encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "1.4" in out
    (project / "TEST_PLAN.md").write_text(GOOD_PLAN.replace("# 2. Подготовка", "## 1.4 Матрица трассировки требований ТЗ\nТекст.\n\n# 2. Подготовка"), encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "нет подраздела 1.4" not in out


def test_bundle_out_writes_utf8_file_and_reports_size(project, capsys):
    out, code = _run(capsys, "bundle", "--out", "context.md")
    assert code == 0 and "Записано: context.md" in out and "тыс. токенов" in out
    raw = (project / "context.md").read_bytes()
    assert raw[:2] not in (b"\xff\xfe", b"\xfe\xff"), "файл должен быть UTF-8, не UTF-16"
    assert "# МОДУЛЬ `Documents/Док/Forms/Ф/Ext/Form/Module.bsl`" in raw.decode("utf-8")


def test_form_elements_include_decorations_even_without_title(project):
    cfg = project / "config-dump"
    xml = cfg / "Documents/Док/Forms/Ф/Ext/Form.xml"
    xml.write_text(xml.read_text(encoding="utf-8").replace(
        "</ChildItems>",
        '<LabelDecoration name="ДекорацияАвтор"><Title><v8:item><v8:lang>ru</v8:lang><v8:content>Автор:</v8:content></v8:item></Title></LabelDecoration>'
        '<LabelDecoration name="ДекорацияОтклонениеРуб"/>'
        '<UsualGroup name="ГруппаБезЗаголовка"/></ChildItems>'), encoding="utf-8")
    meta = P.parse_object_metadata("Documents/Док/Forms/Ф/Ext/Form/Module.bsl", cfg)
    joined = "\n".join(meta["form_elements_all"])
    assert "LabelDecoration: «Автор:»" in joined
    assert "ДекорацияОтклонениеРуб" in joined, "декорация без заголовка должна перечисляться по имени"
    assert "ГруппаБезЗаголовка" not in joined, "группы без заголовка по-прежнему не засоряют список"


# ------------------------------------------------------------------ таблицы без внешних вертикальных черт (GFM)

PIPELESS_PLAN = """# 1. Сводка

## 1.1 Резюме
Текст.

## 1.2 Дефекты

ID | Модуль / объект | Суть проблемы и доказательство | Где в ТЗ | Статус
--- | --- | --- | --- | ---
Д1 | Модуль | Проблема в `ВыгрузитьДвижения` | ТЗ №1 | Подтверждено кодом
Д2 | Модуль | Другая проблема | ТЗ №2 | Гипотеза — проверить на стенде

## 1.3 Трассировка
Текст.

## 1.4 Матрица трассировки требований ТЗ
Текст.

# 2. Подготовка
# 3. Чек-лист

ID | Сценарий | Ожидаемый результат
--- | --- | ---
1 | Запись (Д1) | Запись выполняется (Д2)

# 4. Регрессия
# 5. Негативные
"""


def test_lint_plan_recognises_pipeless_tables_and_defect_ids(project, capsys):
    (project / "TEST_PLAN.md").write_text(PIPELESS_PLAN, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 0, out
    assert "ссылка на дефект" not in out and "нет колонки «Статус»" not in out


def test_lint_plan_checks_pipeless_table_structure(project, capsys):
    bad = PIPELESS_PLAN.replace("Д2 | Модуль | Другая проблема | ТЗ №2 | Гипотеза — проверить на стенде",
                                "Д2 | Модуль | Другая проблема | ТЗ №2")
    (project / "TEST_PLAN.md").write_text(bad, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 1 and "4 столбцов, в шапке 5" in out
    bad = PIPELESS_PLAN.replace("Д1 | Модуль | Проблема в `ВыгрузитьДвижения` | ТЗ №1 | Подтверждено кодом\n",
                                "Д1 | Модуль | Проблема в `ВыгрузитьДвижения` | ТЗ №1 | Подтверждено кодом\n\n")
    (project / "TEST_PLAN.md").write_text(bad, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 1 and "пустая строка внутри таблицы" in out


def test_lint_plan_explains_text_copied_without_markup(project, capsys):
    (project / "TEST_PLAN.md").write_text("\n".join(f"Строка плана {i} без разметки" for i in range(40)), encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 1 and "нет разметки Markdown" in out and "нет обязательного заголовка" not in out


def test_lint_plan_flags_foreign_script_characters(project, capsys):
    (project / "TEST_PLAN.md").write_text(GOOD_PLAN + "\nСлово 回 в тексте.\n", encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 1 and "чужой письменности" in out


# ------------------------------------------------------------------ паспорт объекта, схема компоновки, макеты

def test_passport_register_shows_properties_and_resource_sign(project, capsys):
    out, code = _run(capsys, "passport", "РегистрСведений.ПланКонтр")
    assert code == 0
    assert "InformationRegisterPeriodicity = Month" in out and "WriteMode = RecorderSubordinate" in out
    assert "EnableTotalsSliceLast = true" in out
    assert "`Контрагент` (CatalogRef.Контрагенты; Indexing=Index)" in out
    assert "`Сумма` (xs:decimal 15.2, знак: Nonnegative)" in out


def test_passport_report_includes_dcs_query_links_and_groupings(project, capsys):
    out, code = _run(capsys, "passport", "Отчет.ПланФакт")
    assert code == 0
    assert "`ОсновнаяСхемаКомпоновкиДанных`: схема компоновки данных" in out
    assert "РегистрСведений.ПланКонтр КАК План" in out and "`Контрагент` «Клиент»" in out
    assert "`План`.Контрагент = `Факт`.Контрагент" in out
    assert "`ПроцентВыполнения` = Факт / План * 100" in out and "`План`: Сумма(План)" in out
    assert "`НачалоПериода` «Начало периода»" in out
    assert "Группировка, уровень 1: Отдел" in out and "Группировка, уровень 2: Контрагент" in out
    assert "Выводимые поля: Контрагент" in out


def test_passport_lists_spreadsheet_template_areas_and_commands(project, capsys):
    out, _ = _run(capsys, "passport", "Reports/ПланФакт")
    assert "`Печать`: табличный макет, именованные области: Шапка, Строка" in out
    assert "Команды: `Открыть`" in out


def test_passport_unknown_object_is_error(project, capsys):
    out, code = _run(capsys, "passport", "Отчет.НетТакого")
    assert code == 1 and "не найден" in out


def test_bundle_contains_passports_and_report_schema(project, capsys):
    out, _ = _run(capsys, "bundle")
    assert "ПАСПОРТА НОВЫХ ОБЪЕКТОВ" in out
    assert "## Паспорт объекта `РегистрСведений.ПланКонтр`" in out
    assert "## Схема компоновки данных `Отчет.ПланФакт`" in out and "РегистрСведений.ПланКонтр КАК План" in out


def test_summary_points_to_passport_for_reports_without_code(project, capsys):
    out, _ = _run(capsys, "summary")
    assert "Объекты без кода" in out and "passport Отчет.ПланФакт" in out


# ------------------------------------------------------------------ версия 4: схема, справка, права ролей, решения, plan-diff

def test_dcs_variant_shows_order_filter_parameters_and_conditional_appearance(project, capsys):
    out, _ = _run(capsys, "passport", "Отчет.ПланФакт")
    assert "Сортировка: Контрагент (Desc)" in out
    assert "Отбор: Отдел Equal Продажи" in out
    assert "Значения параметров в варианте: НачалоПериода = (не задано) [не используется] [доступно пользователю]" in out
    assert "поля: План; условие: ПроцентВыполнения Less 100; оформление: BackColor = #FF0000" in out


def test_dcs_query_is_not_truncated_at_160_lines(tmp_path):
    body = "\n".join(f"    Поле{i} КАК П{i}," for i in range(300))
    d = {"datasets": [{"name": "Н", "type": "DataSetQuery", "query": "ВЫБРАТЬ\n" + body, "fields": []}], "links": [],
         "calculated": [], "totals": [], "parameters": [], "variants": []}
    out = "\n".join(P.format_dcs(d))
    assert "Поле299 КАК П299" in out and "запрос усечён" not in out


def test_passport_shows_report_help_text(project, capsys):
    out, _ = _run(capsys, "passport", "Отчет.ПланФакт")
    assert "Справка: есть" in out and "Отчёт показывает выполнение плана по клиентам" in out
    (project / "config-dump/Reports/ПланФакт/Ext/Help/ru.html").unlink()
    out, _ = _run(capsys, "passport", "Отчет.ПланФакт")
    assert "файл справки `Ext/Help/ru.html` в выгрузке не найден" in out


def test_bundle_lists_enabled_role_rights_only(project, capsys):
    out, _ = _run(capsys, "bundle")
    assert "## Права роли `Роль.Р_Просмотр_А`" in out
    assert "- `Report.ПланФакт`: Use, View" in out and "- `InformationRegister.ПланКонтр`: Read" in out
    assert "Update" not in out and "Catalog.Скрытый" not in out, "выключенные права не показываются"


def test_bundle_puts_clarifications_before_summary(project, capsys):
    (project / "input" / "clarifications.md").write_text("Автозаполнение параметра «Куратор» не реализуется (решение разработчика).", encoding="utf-8")
    out, _ = _run(capsys, "bundle")
    assert "# РЕШЕНИЯ И УТОЧНЕНИЯ (приоритетнее ТЗ)" in out and "не реализуется (решение разработчика)" in out
    assert out.index("РЕШЕНИЯ И УТОЧНЕНИЯ") < out.index("# Сводка изменений")


COMPOSITION_DIFF = "\n".join([
    "\t- ***Конфигурация.Тест",
    "\t\t- ***Подсистема.Закупки",
    "\t\t\t- ***Командный интерфейс",
    "\t\t\t\t- ***Порядок команд",
    "\t\t\t\t\t- ***Группа команд - Отчеты",
    "\t\t\t- ***Состав",
    "\t\t\t\t- ***Отчеты",
    "\t\t\t\t\t- <--Отчет.Новый",
    "\t\t\t\t- ***Справочники",
    "\t\t\t\t\t- <--Справочник.Существующий",
    "\t\t- ***Роль.Снабженец",
    "\t\t\t- ***Объекты",
    "\t\t\t\t- ***Тест",
    "\t\t\t\t\t- ***Отчеты",
    "\t\t\t\t\t\t- <--Объект - Новый",
    "\t\t- ***ОбщаяФорма.ФормаКонстант",
    "\t\t\t- ***Реквизиты",
    "\t\t\t\t- ***Реквизит - НаборКонстант",
    "\t\t\t\t\t- ***Использовать всегда",
    "\t\t\t\t\t\t- -->НаборКонстант.Параметр",
    "\t\t- <--Отчет.Новый",
    "",
])


def test_parse_diff_reports_composition_role_wording_and_form_attribute_parent(tmp_path):
    diff = tmp_path / "d.txt"
    diff.write_text(COMPOSITION_DIFF, encoding="utf-8")
    _, meta, _ = P.parse_diff(diff, tmp_path / "config-dump")
    joined = "\n".join(meta)
    assert "Состав подсистемы `Подсистема.Закупки`: добавлено `Отчет.Новый`" in joined
    assert "Командный интерфейс подсистемы `Подсистема.Закупки`: изменён порядок команд в группе «Отчеты»" in joined
    assert "Изменена роль `Роль.Снабженец`: добавлено: Объект - Новый (Объекты → Тест → Отчеты)" in joined
    assert "<--" not in joined and "-->" not in joined, "сырые маркеры отчёта не должны попадать в сводку"
    assert "Изменён `Реквизит - НаборКонстант` (ОбщаяФорма.ФормаКонстант → Реквизиты)" in joined
    assert "удалено: НаборКонстант.Параметр" in joined
    assert joined.count("Новый объект метаданных: `Отчет.Новый`") == 1
    assert "Новый объект метаданных: `Справочник.Существующий`" not in joined, "включение существующего объекта в подсистему — не его создание"


def test_lint_plan_allows_technical_mixed_script_words_but_not_corruption(project, capsys):
    plan = GOOD_PLAN + "\nФункция ЕСТЬNULL и класс HTTPСоединение допустимы, а слово Cadaждый — нет; значение true допустимо.\n"
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, code = _run(capsys, "lint-plan")
    assert code == 1 and "Cadaждый" in out and "ЕСТЬNULL" not in out and "HTTPСоединение" not in out
    assert "`true`" not in out


def test_lint_plan_resolves_identifiers_from_context_md_and_warns_about_english(project, capsys):
    (project / "context.md").write_text("Поле ЕстьПробелКурируемой и набор НаборДанныхПлан описаны в схеме.", encoding="utf-8")
    plan = GOOD_PLAN + "\nСм. `ЕстьПробелКурируемой` и `НаборДанныхПлан`, а также `ВыдуманноеИмяПоля`. Therefore either вариант.\n"
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "ВыдуманноеИмяПоля" in out and "ЕстьПробелКурируемой" not in out and "НаборДанныхПлан" not in out
    assert "английские слова вне кода" in out and "either" in out


def test_lint_plan_warns_about_defect_id_collision_with_test_documents(project, capsys):
    plan = PIPELESS_PLAN + "\n## Данные\n\nID | Документ\n--- | ---\nД-01 | Сертификат\nД-14 | Декларация\n"
    (project / "TEST_PLAN.md").write_text(plan, encoding="utf-8")
    out, _ = _run(capsys, "lint-plan")
    assert "совпадающие по написанию с ID дефектов: Д-01, Д-14" in out
    assert "ссылка на дефект Д14" not in out


def _plan_text(defects, tests):
    d = "\n".join(f"{i} | Модуль | {txt} | ТЗ | {st}" for i, txt, st in defects)
    t = "\n".join(f"{i} | Сценарий | {txt}" for i, txt in tests)
    return ("# 1. Сводка\n\n## 1.2 Дефекты\n\nID | Модуль | Суть проблемы | Где в ТЗ | Статус\n--- | --- | --- | --- | ---\n" + d +
            "\n\n# 3. Чек-лист\n\nID | Сценарий | Ожидаемый результат\n--- | --- | ---\n" + t + "\n")


def test_plan_diff_detects_renumbering_status_changes_and_rewrites(tmp_path, capsys):
    old = _plan_text(
        [("Д-1", "Автозаполнение параметра Куратор текущим сотрудником не реализовано в схеме отчёта", "Гипотеза"),
         ("Д-2", "Имя объекта отчёта отличается от ТЗ: нет префикса пт в названии", "Подтверждено кодом"),
         ("Д-3", "Запрос обрезан и не видно ветвь единиц измерения для позиций без деталей", "Гипотеза")],
        [("ТК-01", "Открыть отчёт и проверить заполненность параметра куратора"), ("ТК-02", "Проверить итоги по отделу"),
         ("ТК-03", "Проверить роль просмотра")])
    new = _plan_text(
        [("Д-1", "Имя объекта отчёта отличается от ТЗ: нет префикса пт в названии", "Подтверждено кодом"),
         ("Д-2", "Запрос обрезан и не видно ветвь единиц измерения для позиций без деталей", "Подтверждено кодом")],
        [("ТК-01", "Открыть отчёт: параметр куратора пуст, показан весь отдел"), ("ТК-02", "Проверить итоги по отделу"),
         ("ТК-03", "Новый тест вставлен в середину"), ("ТК-04", "Проверить роль просмотра")])
    a, b = tmp_path / "old.md", tmp_path / "new.md"
    a.write_text(old, encoding="utf-8")
    b.write_text(new, encoding="utf-8")
    out, code = _run(capsys, "plan-diff", str(a), str(b))
    assert code == 0
    assert "`Д-2` → `Д-1`" in out and "`Д-3` → `Д-2`" in out, "перенумерация должна быть видна"
    assert "`Д-1` **удалён**" in out and "Автозаполнение" in out
    assert "статус: «Гипотеза» → «Подтверждено кодом»" in out
    assert "`ТК-03` → `ТК-04`" not in out or "Проверить роль просмотра" in out
    assert "перенумерованы дефекты (2)" in out
    assert "| Тест-кейсы" in out and "| 3 | 4 |" in out


def test_plan_diff_reports_missing_file(tmp_path, capsys):
    out, code = _run(capsys, "plan-diff", str(tmp_path / "нет.md"), str(tmp_path / "нет2.md"))
    assert code == 1 and "файл не найден" in out
