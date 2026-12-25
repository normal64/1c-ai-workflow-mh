import re
import xml.etree.ElementTree as ET
from pathlib import Path

PROC_START_RE = re.compile(
    r"^\s*(?:&[^\n]+\s+)*(?:Асинх\s+)?(Процедура|Функция)\s+([\w]+)\s*\(",
    re.IGNORECASE,
)
PROC_END_RE = re.compile(r"^\s*Конец(Процедуры|Функции)\b", re.IGNORECASE)

META_TYPE_MAP = {
    "Справочник": "Catalogs",
    "Документ": "Documents",
    "Обработка": "DataProcessors",
    "Отчет": "Reports",
    "РегистрСведений": "InformationRegisters",
    "РегистрНакопления": "AccumulationRegisters",
    "РегистрБухгалтерии": "AccountingRegisters",
    "РегистрРасчета": "CalculationRegisters",
    "ПланВидовХарактеристик": "ChartsOfCharacteristicTypes",
    "ПланСчетов": "ChartsOfAccounts",
    "ПланВидовРасчета": "ChartsOfCalculationTypes",
    "ПланОбмена": "ExchangePlans",
    "БизнесПроцесс": "BusinessProcesses",
    "Задача": "Tasks",
    "ОбщийМодуль": "CommonModules",
    "ОбщаяФорма": "CommonForms",
    "ОбщаяКоманда": "CommonCommands",
    "ЖурналДокументов": "DocumentJournals",
    "Перечисление": "Enums",
    "Константа": "Constants",
    "Роль": "Roles",
    "ПодпискаНаСобытие": "EventSubscriptions",
    "РегламентноеЗадание": "ScheduledJobs",
    "HTTPСервис": "HTTPServices",
    "WebСервис": "WebServices",
}

STANDARD_SYNONYMS = {
    "Number": "Номер",
    "Date": "Дата",
    "Posted": "Проведён",
    "DeletionMark": "Пометка удаления",
    "Code": "Код",
    "Description": "Наименование",
    "Parent": "Родитель",
    "Owner": "Владелец",
    "IsFolder": "Это группа",
    "LineNumber": "Номер строки",
    "Period": "Период",
    "Recorder": "Регистратор",
    "Active": "Активность",
}

EVENT_SYNONYMS = {
    "OnChange": "ПриИзменении",
    "StartChoice": "НачалоВыбора",
    "ChoiceProcessing": "ОбработкаВыбора",
    "Clearing": "Очистка",
    "Opening": "Открытие",
    "Selection": "Выбор",
    "OnActivateRow": "ПриАктивизацииСтроки",
    "BeforeAddRow": "ПередНачаломДобавления",
    "BeforeDeleteRow": "ПередУдалением",
    "OnStartEdit": "ПриНачалеРедактирования",
    "OnEditEnd": "ПриОкончанииРедактирования",
    "AfterDeleteRow": "ПослеУдаления",
    "Click": "Нажатие",
    "OnCreateAtServer": "ПриСозданииНаСервере",
    "OnOpen": "ПриОткрытии",
    "BeforeClose": "ПередЗакрытием",
    "OnClose": "ПриЗакрытии",
    "OnGetDataAtServer": "ПриПолученииДанныхНаСервере",
    "BeforeWrite": "ПередЗаписью",
    "BeforeWriteAtServer": "ПередЗаписьюНаСервере",
    "AfterWrite": "ПослеЗаписи",
    "AfterWriteAtServer": "ПослеЗаписиНаСервере",
    "OnReadAtServer": "ПриЧтенииНаСервере",
    "NotificationProcessing": "ОбработкаОповещения",
    "FillCheckProcessingAtServer": "ОбработкаПроверкиЗаполненияНаСервере",
    "AutoComplete": "АвтоПодбор",
    "TextEditEnd": "ОкончаниеВводаТекста",
    "BeforeRowChange": "ПередНачаломИзменения",
    "BeforeEditEnd": "ПередОкончаниемРедактирования",
    "OnActivateCell": "ПриАктивизацииЯчейки",
    "OnActivateField": "ПриАктивизацииПоля",
    "ValueChoice": "ВыборЗначения",
    "NewWriteProcessing": "ОбработкаЗаписиНовогоОбъекта",
    "OnLoadDataFromSettingsAtServer": "ПриЗагрузкеДанныхИзНастроекНаСервере",
    "OnSaveDataInSettingsAtServer": "ПриСохраненииДанныхВНастройкахНаСервере",
    "ExternalEvent": "ВнешнееСобытие",
    "URLProcessing": "ОбработкаНавигационнойСсылки",
    "DragStart": "НачалоПеретаскивания",
    "Drop": "Перетаскивание",
}

DERIVED_TYPE_RE = re.compile(
    r"^(Документ|Справочник|Перечисление|РегистрНакопления|РегистрСведений|РегистрБухгалтерии|РегистрРасчета|"
    r"Обработка|Отчет|ПланВидовХарактеристик|ПланСчетов|ПланВидовРасчета|ПланОбмена|БизнесПроцесс|Задача)"
    r"(Ссылка|Объект|Менеджер|Список|Выборка|НаборЗаписей|Запись|КлючЗаписи|Константа|Остатки|Обороты|ОстаткиИОбороты)\."
)

SET_ACTION_RE = re.compile(
    r'(?:Элементы\.)?([\w]+)\.УстановитьДействие\s*\(\s*"([^"]+)"\s*,\s*"([\w]+)"',
    re.IGNORECASE,
)

# Значимые строки вне процедур: пустые строки, комментарии и директивы препроцессора
# (#Область, #Если ...) сами по себе не являются «объявлениями / инициализацией».
_TRIVIAL_OUTSIDE_RE = re.compile(r"^\s*(//.*|#.*|&.*)?$")

_VALIDATION_PROCS = (
    "обработкапроверкизаполнения", "передзаписью", "призаписи", "обработкапроведения",
    "передудалением", "обработказаполнения", "обработкаудаленияпроведения",
)
MAX_VALIDATION_CHECKS = 25
MAX_FORM_ELEMENTS = 80

_TEXT_CACHE: dict[tuple[Path, float], str] = {}
_LINES_CACHE: dict[tuple[Path, float], list[str]] = {}
_BSL_FILES_CACHE: dict[Path, list[Path]] = {}


def clean_bsl(text: str) -> str:
    return text.replace("\t", "    ")


def split_lines(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def read_text_auto(path: Path, cache: bool = True) -> str:
    if cache:
        mtime = path.stat().st_mtime if path.exists() else 0.0
        key = (path, mtime)
        if key in _TEXT_CACHE:
            return _TEXT_CACHE[key]

    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        res = raw.decode("utf-16")
    else:
        try:
            res = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            res = raw.decode("cp1251", errors="replace")

    if cache:
        _TEXT_CACHE[key] = res
    return res


def _read_clean_lines(path: Path) -> list[str]:
    mtime = path.stat().st_mtime if path.exists() else 0.0
    key = (path, mtime)
    if key not in _LINES_CACHE:
        _LINES_CACHE[key] = split_lines(clean_bsl(read_text_auto(path)))
    return _LINES_CACHE[key]


def _get_all_bsl_files(config_dir: Path) -> list[Path]:
    if config_dir not in _BSL_FILES_CACHE:
        _BSL_FILES_CACHE[config_dir] = sorted(config_dir.rglob("*.bsl"))
    return _BSL_FILES_CACHE[config_dir]


def _child_text(elem: ET.Element, *path: str) -> str:
    cur = elem
    for name in path:
        cur = next((c for c in cur if c.tag.split("}")[-1] == name), None)
        if cur is None:
            return ""
    return (cur.text or "").strip()


def _sig_is_export(lines: list[str], idx: int) -> bool:
    depth, seen, sig = 0, False, []
    for line in lines[idx - 1 : min(len(lines), idx + 12)]:
        code = line.split("//")[0]
        sig.append(code)
        depth += code.count("(") - code.count(")")
        seen = seen or ("(" in code)
        if seen and depth <= 0:
            break
    return bool(re.search(r"\)\s*Экспорт\b", " ".join(sig), re.IGNORECASE))


def _resolve_extension_prefix(ext_name: str, config_dir: Path) -> str:
    ext_root = config_dir / "Extensions"
    if not ext_root.exists():
        return f"Extensions/{ext_name}/"

    direct = ext_root / ext_name
    if direct.exists():
        return f"Extensions/{ext_name}/"

    for cfg_xml in ext_root.glob("*/Configuration.xml"):
        try:
            root = ET.parse(cfg_xml).getroot()
            name_val = _child_text(root[0], "Properties", "Name") if len(root) > 0 else ""
            if name_val.lower() == ext_name.lower():
                return f"Extensions/{cfg_xml.parent.name}/"
        except ET.ParseError:
            pass

    return f"Extensions/{ext_name}/"


def _meta_to_bsl_path(obj_stack: list[str], module_type: str, config_dir: Path | None = None) -> str | None:
    if not obj_stack:
        return None

    prefix = ""
    work_stack = list(obj_stack)
    if work_stack[0].startswith("Расширение."):
        ext_parts = work_stack[0].split(".")
        if len(ext_parts) >= 2:
            if config_dir is not None:
                prefix = _resolve_extension_prefix(ext_parts[1], config_dir)
            else:
                prefix = f"Extensions/{ext_parts[1]}/"
        work_stack = work_stack[1:]
        if not work_stack:
            return None

    m_low = module_type.lower()
    if work_stack[0].startswith("Конфигурация."):
        if "управляемого приложения" in m_low:
            return f"{prefix}Ext/ManagedApplicationModule.bsl"
        if "обычного приложения" in m_low:
            return f"{prefix}Ext/OrdinaryApplicationModule.bsl"
        if "сеанса" in m_low:
            return f"{prefix}Ext/SessionModule.bsl"
        if "внешнего соединения" in m_low:
            return f"{prefix}Ext/ExternalConnectionModule.bsl"
        return None

    root_parts = work_stack[0].split(".")
    if len(root_parts) < 2:
        return None

    ru_type, obj_name = root_parts[0], root_parts[1]
    en_folder = META_TYPE_MAP.get(ru_type)
    if not en_folder:
        return None

    if en_folder == "CommonModules":
        return f"{prefix}{en_folder}/{obj_name}/Ext/Module.bsl"
    if en_folder == "CommonForms":
        return f"{prefix}{en_folder}/{obj_name}/Ext/Form/Module.bsl"
    if en_folder == "CommonCommands":
        return f"{prefix}{en_folder}/{obj_name}/Ext/CommandModule.bsl"

    form_name = None
    command_name = None
    for item in work_stack:
        if ".Форма." in item:
            form_name = item.split(".Форма.")[-1].split(".")[0]
        elif ".Команда." in item:
            command_name = item.split(".Команда.")[-1].split(".")[0]

    if form_name:
        return f"{prefix}{en_folder}/{obj_name}/Forms/{form_name}/Ext/Form/Module.bsl"
    if command_name:
        return f"{prefix}{en_folder}/{obj_name}/Commands/{command_name}/Ext/CommandModule.bsl"

    if "модуль объекта" in m_low:
        return f"{prefix}{en_folder}/{obj_name}/Ext/ObjectModule.bsl"
    if "модуль менеджера значения" in m_low:
        return f"{prefix}{en_folder}/{obj_name}/Ext/ValueManagerModule.bsl"
    if "модуль менеджера" in m_low:
        return f"{prefix}{en_folder}/{obj_name}/Ext/ManagerModule.bsl"
    if "модуль набора записей" in m_low:
        return f"{prefix}{en_folder}/{obj_name}/Ext/RecordSetModule.bsl"
    if "модуль" in m_low:
        return f"{prefix}{en_folder}/{obj_name}/Ext/Module.bsl"

    return None


def _collect_new_object_modules(obj_spec: str, config_dir: Path) -> list[str]:
    parts = obj_spec.split(".")
    if len(parts) < 2:
        return []
    ru_type, obj_name = parts[0], parts[1]
    en_folder = META_TYPE_MAP.get(ru_type)
    if not en_folder:
        return []

    if ".Форма." in obj_spec:
        form_name = obj_spec.split(".Форма.")[-1].split(".")[0]
        obj_dir = config_dir / en_folder / obj_name / "Forms" / form_name
    else:
        obj_dir = config_dir / en_folder / obj_name

    if not obj_dir.exists():
        return []

    return [p.relative_to(config_dir).as_posix() for p in sorted(obj_dir.rglob("*.bsl"))]


def _norm_code(s: str) -> str:
    s = s.strip()
    if s.startswith(("< ", "> ")):
        s = s[2:].strip()
    if s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    return " ".join(s.replace("·", " ").replace("\t", " ").split())


def _is_meaningful_diff_block(diff_lines: list[str]) -> bool:
    if not diff_lines:
        return True
    old_c, new_c = [], []
    for dl in diff_lines:
        s = dl.strip()
        if s.startswith("< "):
            val = _norm_code(s)
            if val:
                old_c.append(val)
        elif s.startswith("> "):
            val = _norm_code(s)
            if val:
                new_c.append(val)
        elif s.startswith('"'):
            val = _norm_code(s)
            if val:
                new_c.append(val)
    return old_c != new_c


def _extract_old_snippet(diff_lines: list[str], range_kind: str) -> list[str]:
    old_lines = []
    for dl in diff_lines:
        st = dl.strip()
        if st.startswith("< "):
            txt = st[2:].strip()
            if txt.startswith('"') and txt.endswith('"'):
                txt = txt[1:-1]
            old_lines.append(txt.replace("·", " "))
        elif range_kind == "Объект присутствует только в первой конфигурации" and st.startswith('"'):
            txt = st[1:-1] if st.endswith('"') else st[1:]
            old_lines.append(txt.replace("·", " "))
    return old_lines


def _range_matches_dump(
    bsl_rel: str,
    range_kind: str,
    s_l: int,
    e_l: int,
    diff_lines: list[str],
    config_dir: Path,
) -> bool:
    bsl_path = config_dir / bsl_rel
    if not bsl_path.exists():
        return False

    if range_kind == "Изменено":
        return True

    dump_lines = _read_clean_lines(bsl_path)
    sample = []
    for dl in diff_lines:
        st = dl.strip()
        if st.startswith(("> ", "< ", '"')):
            v = _norm_code(st)
            if len(v) >= 6:
                sample.append(v)

    if not sample:
        return range_kind != "Объект присутствует только в первой конфигурации"

    window = {_norm_code(ln) for ln in dump_lines[max(0, s_l - 3) : min(len(dump_lines), e_l + 3)]}
    matches = sum(1 for s in sample if s in window)

    if range_kind == "Объект присутствует только в первой конфигурации":
        return matches == len(sample)

    return True


def parse_diff(
    diff_path: Path, config_dir: Path
) -> tuple[dict[str, list[int]], list[str], dict[str, list[str]]]:
    changes: dict[str, list[int]] = {}
    meta_changes: list[str] = []
    deleted_snippets: dict[str, list[str]] = {}
    if not diff_path.exists():
        return changes, meta_changes, deleted_snippets

    text = read_text_auto(diff_path)
    lines = split_lines(text)

    if any(line.startswith("+++ ") for line in lines[:50]):
        current_file = None
        new_line_num = 0
        for line in lines:
            if line.startswith("+++ "):
                raw_path = line[4:].strip().split("\t")[0]
                raw_path = re.sub(r"^(b/|config-dump/)", "", raw_path)
                current_file = raw_path.replace("\\", "/")
                if current_file.endswith(".bsl"):
                    changes.setdefault(current_file, [])
                else:
                    current_file = None
            elif line.startswith("@@ ") and current_file:
                m = re.search(r"\+(\d+)", line)
                if m:
                    new_line_num = int(m.group(1))
            elif current_file:
                if line.startswith("+") and not line.startswith("+++"):
                    changes[current_file].append(new_line_num)
                    new_line_num += 1
                elif line.startswith("-") and not line.startswith("---"):
                    changes[current_file].append(new_line_num)
                    deleted_snippets.setdefault(current_file, []).append(f"- (ок. стр. {new_line_num}) {line[1:]}")
                else:
                    new_line_num += 1
        return (
            {k: sorted(set(v)) for k, v in changes.items() if v},
            meta_changes,
            deleted_snippets,
        )

    stack: list[tuple[int, str]] = []
    current_bsl: str | None = None
    in_help = False
    pending_meta_node: str | None = None
    pending_meta_indent: int = -1
    pending_meta_details: list[str] = []
    pending_meta_ctx: str = ""
    pending_range: tuple[str, int, int] | None = None
    pending_range_lines: list[str] = []

    def flush_range() -> None:
        nonlocal pending_range, pending_range_lines
        if pending_range and current_bsl:
            r_kind, s_l, e_l = pending_range
            if _is_meaningful_diff_block(pending_range_lines):
                old_code = _extract_old_snippet(pending_range_lines, r_kind)
                if old_code:
                    header = f"[Было в строках {s_l}–{e_l}]:"
                    deleted_snippets.setdefault(current_bsl, []).append(
                        header + "\n" + "\n".join(f"< {ln}" for ln in old_code)
                    )

                if _range_matches_dump(current_bsl, r_kind, s_l, e_l, pending_range_lines, config_dir):
                    changes[current_bsl].extend(range(s_l, e_l + 1))
                elif r_kind == "Объект присутствует только в первой конфигурации":
                    meta_changes.append(
                        f"Удалён фрагмент кода в `{current_bsl}` (строки {s_l}–{e_l} в исходной версии)"
                    )
        pending_range = None
        pending_range_lines = []

    def flush_meta() -> None:
        nonlocal pending_meta_node, pending_meta_indent, pending_meta_details, pending_meta_ctx
        if pending_meta_node:
            if pending_meta_node.startswith("Роль."):
                short_details = [
                    d for d in pending_meta_details
                    if d.startswith(("добавлено", "удалено")) or any(k in d for k in ("Интерактивное удаление", "История данных"))
                ]
                summary = " | ".join(short_details[:6])
                if len(short_details) > 6:
                    summary += f" ... (ещё {len(short_details) - 6} изм.)"
                meta_changes.append(
                    f"Изменена роль `{pending_meta_node}`" + (f": {summary}" if summary else "")
                )
            elif pending_meta_details:
                where = f" ({pending_meta_ctx})" if pending_meta_ctx else ""
                meta_changes.append(f"Изменён `{pending_meta_node}`{where}: " + " | ".join(pending_meta_details))
            else:
                meta_changes.append(f"`{pending_meta_node}`")
        pending_meta_node = None
        pending_meta_indent = -1
        pending_meta_details = []
        pending_meta_ctx = ""

    def _crumbs_below(indent_floor: int, exclude: str) -> str:
        names = [lbl for ind, lbl in stack if ind > indent_floor and lbl != exclude]
        return " → ".join(names)

    def _nearest(prefixes: tuple[str, ...], skip_last: bool = True) -> str:
        items = stack[:-1] if skip_last else stack
        return next((lbl for _, lbl in reversed(items) if lbl.startswith(prefixes)), "")

    new_object_prefixes: list[str] = []   # «Справочник.X.» — потомки не перечисляем по одному
    fallback_seen: set[str] = set()

    def _is_child_of_new_object(label: str) -> bool:
        return any(label.startswith(p) for p in new_object_prefixes)

    node_re = re.compile(r"^([ \t]*)-[ \t]+(\*\*\*|-->|<--|\^)[ \t]*(.+)$")
    # Реальный формат: «- Модуль менеджера - Различаются значения», «- <--Модуль объекта» (маркер без пробела).
    mod_re = re.compile(
        r"^([ \t]*)-[ \t]+(<--|-->)?[ \t]*(Модуль(?:[ \t]+[\w]+)*?)"
        r"(?:[ \t]+-[ \t]+Различаются значения.*|[ \t]*)$",
        re.IGNORECASE,
    )
    range_re = re.compile(
        r"^[ \t]*(Изменено|Объект присутствует только во второй конфигурации|Объект присутствует только в первой конфигурации):[ \t]*(\d+)[ \t]*-[ \t]*(\d+)"
    )
    meta_diff_val_re = re.compile(r"^[ \t]*(<--|-->)[ \t]*(.+)$")

    for line in lines:
        if not line.strip():
            continue

        m_mod = mod_re.match(line)
        if m_mod:
            flush_range()
            flush_meta()
            in_help = False
            indent = len(m_mod.group(1))
            mod_marker = m_mod.group(2)
            mod_name = m_mod.group(3)
            while stack and stack[-1][0] >= indent:
                stack.pop()

            obj_stack = [item[1] for item in stack if item[1] != "Справочная информация"]
            if len(obj_stack) > 1 and obj_stack[0].startswith("Конфигурация."):
                obj_stack = obj_stack[1:]

            current_bsl = _meta_to_bsl_path(obj_stack, mod_name, config_dir)
            if mod_marker == "-->":
                meta_changes.append(f"Удалён модуль: `{mod_name}` ({' -> '.join(obj_stack[-2:])})")
                current_bsl = None
            elif current_bsl:
                if mod_marker == "<--":
                    changes[current_bsl] = [-1]
                else:
                    changes.setdefault(current_bsl, [])
            continue

        m_node = node_re.match(line)
        if m_node:
            flush_range()
            indent = len(m_node.group(1))
            marker = m_node.group(2)
            label = m_node.group(3).strip()

            if pending_meta_node and indent <= pending_meta_indent:
                flush_meta()

            while stack and stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, label))

            current_bsl = None
            in_help = any("Справочная информация" in item[1] for item in stack)
            if in_help:
                continue

            if pending_meta_node and indent > pending_meta_indent:
                if marker in ("-->", "<--"):
                    word = "добавлено" if marker == "<--" else "удалено"
                    where = _crumbs_below(pending_meta_indent, label)
                    pending_meta_details.append(f"{word}: {label}" + (f" ({where})" if where else ""))
                elif marker == "***":
                    pending_meta_details.append(f"[{label}]")
                continue

            if marker in ("<--", "-->"):
                if DERIVED_TYPE_RE.match(label):
                    continue
                # Состав подсистемы / общего реквизита / критерия отбора: это ссылка на объект, а не его создание.
                if any(lbl == "Состав" for _, lbl in stack[:-1]):
                    owner = next((lbl for _, lbl in reversed(stack[:-1]) if "." in lbl and not lbl.startswith("Конфигурация.")), "")
                    kind = "Состав подсистемы" if owner.startswith("Подсистема.") else "Состав"
                    verb = "добавлено" if marker == "<--" else "удалено"
                    meta_changes.append(f"{kind} `{owner}`: {verb} `{label}`")
                    continue
                action_word = "Добавлен" if marker == "<--" else "Удалён"
                parts_lbl = label.split(".")
                if len(parts_lbl) == 2 and not label.startswith("Конфигурация."):
                    if marker == "<--":
                        new_object_prefixes.append(label + ".")
                        new_mods = _collect_new_object_modules(label, config_dir)
                        for bsl_rel in new_mods:
                            changes[bsl_rel] = [-1]
                        meta_changes.append(f"Новый объект метаданных: `{label}`")
                    else:
                        meta_changes.append(f"Удалён объект метаданных: `{label}`")
                elif ".Форма." in label and len(parts_lbl) == 4:
                    if marker == "<--":
                        new_mods = _collect_new_object_modules(label, config_dir)
                        for bsl_rel in new_mods:
                            changes[bsl_rel] = [-1]
                    if not _is_child_of_new_object(label):
                        meta_changes.append(f"{action_word}а форма: `{label}`")
                elif any(x in label for x in (".Реквизит.", ".Измерение.", ".Ресурс.", ".ТабличнаяЧасть.", ".ЗначениеПеречисления.")):
                    if not _is_child_of_new_object(label):
                        meta_changes.append(f"{action_word} элемент метаданных: `{label}`")
                elif _is_child_of_new_object(label):
                    pass
                elif label.startswith("Реквизит - ") and len(stack) >= 3:
                    parent_ctx = " -> ".join(x[1] for x in stack[1:-1] if "Конфигурация." not in x[1])
                    meta_changes.append(f"{action_word} реквизит формы ({parent_ctx}): `{label}`")
                else:
                    # Подсистемы, команды, командный интерфейс и прочее: раньше терялось молча.
                    crumbs = [x[1] for x in stack if not x[1].startswith("Конфигурация.")]
                    path = " → ".join(crumbs[-4:])
                    key = f"{action_word}|{path}"
                    if key not in fallback_seen:
                        fallback_seen.add(key)
                        meta_changes.append(f"{action_word} (прочее): {path}")
            elif marker == "***":
                if (
                    any(x in label for x in (".Реквизит.", ".Измерение.", ".Ресурс.", ".ТабличнаяЧасть."))
                    or label.startswith("Реквизит - ")
                    or label.startswith("Роль.")
                ):
                    pending_meta_node = label
                    pending_meta_indent = indent
                    pending_meta_ctx = ""
                    if label.startswith("Реквизит - "):
                        pending_meta_ctx = " → ".join(
                            lbl for _, lbl in stack[:-1] if not lbl.startswith("Конфигурация."))
                elif label.startswith("Группа команд") and any(lbl == "Порядок команд" for _, lbl in stack[:-1]):
                    subsys = _nearest(("Подсистема.",))
                    group = label.split(" - ", 1)[-1]
                    meta_changes.append(f"Командный интерфейс подсистемы `{subsys or '?'}`: изменён порядок команд в группе «{group}»")
            continue

        if pending_meta_node:
            m_val = meta_diff_val_re.match(line)
            if m_val:
                word = "добавлено" if m_val.group(1) == "<--" else "удалено"
                pending_meta_details.append(f"{word}: {m_val.group(2).strip()}")
                continue

        if current_bsl and not in_help:
            m_rng = range_re.match(line)
            if m_rng:
                flush_range()
                pending_range = (m_rng.group(1), int(m_rng.group(2)), int(m_rng.group(3)))
            elif pending_range is not None:
                pending_range_lines.append(line)

    flush_range()
    flush_meta()
    cleaned_changes = {
        k: ([-1] if -1 in v else sorted(set(v)))
        for k, v in changes.items()
        if v
    }
    dedup_meta = list(dict.fromkeys(meta_changes))
    return cleaned_changes, dedup_meta, deleted_snippets


def extract_affected_procedures(bsl_path: Path, changed_lines: list[int], preview_limit: int = 250) -> list[dict]:
    if not bsl_path.exists():
        return []

    lines = _read_clean_lines(bsl_path)

    if changed_lines == [-1]:
        preview_lines = lines[:preview_limit]
        code_slice = "\n".join(f"> {i}: {line}" for i, line in enumerate(preview_lines, start=1))
        if len(lines) > preview_limit:
            code_slice += f"\n... (ещё {len(lines) - preview_limit} строк нового модуля; нужную процедуру читайте через read-proc)"
        toc = list_procedures(lines)
        return [{
            "name": f"НовыйМодуль (всего {len(lines)} строк)", "start": 1, "end": len(preview_lines),
            "code": code_slice, "is_export": True, "new_module": True, "toc": toc,
        }]

    blocks = []
    all_ranges: list[tuple[int, int]] = []
    in_proc = False
    proc_name = ""
    proc_start = 0
    is_export = False

    for idx, line in enumerate(lines, start=1):
        m_start = PROC_START_RE.match(line)
        if m_start and not in_proc:
            in_proc = True
            proc_name = m_start.group(2)
            proc_start = idx
            is_export = _sig_is_export(lines, idx)
            if proc_start > 1 and lines[proc_start - 2].strip().startswith("&"):
                proc_start -= 1
        elif PROC_END_RE.match(line) and in_proc:
            proc_end = idx
            all_ranges.append((proc_start, proc_end))
            if any(proc_start <= cl <= proc_end for cl in changed_lines):
                total_len = proc_end - proc_start + 1
                if total_len > 120:
                    first_chg = min(cl for cl in changed_lines if proc_start <= cl <= proc_end)
                    last_chg = max(cl for cl in changed_lines if proc_start <= cl <= proc_end)
                    s = max(proc_start, first_chg - 25)
                    e = min(proc_end, last_chg + 35)
                    header_end = min(proc_start + 14, s - 1)
                    code_parts = []
                    if header_end >= proc_start:
                        code_parts.extend(f"  {i}: {lines[i - 1]}" for i in range(proc_start, header_end + 1))
                        if s - header_end - 1 > 0:
                            code_parts.append(f"  ... [пропущено {s - header_end - 1} строк] ...")
                    code_parts.extend(
                        f"{'>' if i in changed_lines else ' '} {i}: {lines[i - 1]}"
                        for i in range(s, e + 1)
                    )
                    code_slice = "\n".join(code_parts)
                else:
                    s, e = proc_start, proc_end
                    code_slice = "\n".join(
                        f"{'>' if i in changed_lines else ' '} {i}: {lines[i - 1]}"
                        for i in range(proc_start, proc_end + 1)
                    )
                blocks.append({
                    "name": proc_name,
                    "start": s,
                    "end": e,
                    "code": code_slice,
                    "is_export": is_export,
                })
            in_proc = False

    # Строки вне процедур: только значимые (не пустые, не комментарии, не #Область/#Если),
    # номера за пределами файла отбрасываются (рассинхрон diff и дампа).
    orphan_lines = sorted(
        c for c in changed_lines
        if 0 < c <= len(lines)
        and not any(a <= c <= b for a, b in all_ranges)
        and not _TRIVIAL_OUTSIDE_RE.match(lines[c - 1])
    )
    orphan_blocks = []
    for grp in _cluster(orphan_lines, gap=15):
        s = 1
        for _, p_end in all_ranges:
            if p_end < grp[0]:
                s = p_end + 1
        e = len(lines)
        for p_start, _ in all_ranges:
            if p_start > grp[-1]:
                e = p_start - 1
                break
        if e - s > 60:
            s = max(s, grp[0] - 15)
            e = min(e, grp[-1] + 15)
        code_slice = "\n".join(
            f"{'>' if i in orphan_lines else ' '} {i}: {lines[i - 1]}" for i in range(s, e + 1)
        )
        orphan_blocks.append({
            "name": f"МодульВнеПроцедур (строки {grp[0]}–{grp[-1]})", "start": s, "end": e,
            "code": code_slice, "is_export": False,
        })
    blocks = orphan_blocks + blocks

    return blocks


def _cluster(nums: list[int], gap: int = 15) -> list[list[int]]:
    if not nums:
        return []
    groups, cur = [], [nums[0]]
    for n in nums[1:]:
        if n - cur[-1] <= gap:
            cur.append(n)
        else:
            groups.append(cur)
            cur = [n]
    groups.append(cur)
    return groups


def list_procedures(lines: list[str]) -> list[dict]:
    """Оглавление модуля: имя, экспортность, директива, диапазон строк."""
    toc, in_proc, start, name, export = [], False, 0, "", False
    for idx, line in enumerate(lines, start=1):
        m = PROC_START_RE.match(line)
        if m and not in_proc:
            in_proc, start, name, export = True, idx, m.group(2), _sig_is_export(lines, idx)
            directive = lines[idx - 2].strip() if idx > 1 and lines[idx - 2].strip().startswith("&") else ""
            toc.append({"name": name, "start": start, "end": None, "is_export": export, "directive": directive})
        elif PROC_END_RE.match(line) and in_proc:
            toc[-1]["end"] = idx
            in_proc = False
    return toc


MANAGER_COLLECTIONS = {
    "DataProcessors": "Обработки", "Catalogs": "Справочники", "Documents": "Документы", "Reports": "Отчеты",
    "InformationRegisters": "РегистрыСведений", "AccumulationRegisters": "РегистрыНакопления",
    "AccountingRegisters": "РегистрыБухгалтерии", "CalculationRegisters": "РегистрыРасчета",
    "ChartsOfCharacteristicTypes": "ПланыВидовХарактеристик", "ChartsOfAccounts": "ПланыСчетов",
    "ChartsOfCalculationTypes": "ПланыВидовРасчета", "ExchangePlans": "ПланыОбмена",
    "BusinessProcesses": "БизнесПроцессы", "Tasks": "Задачи", "Enums": "Перечисления",
}


def find_reverse_dependencies(
    procs: list, exclude_file: Path, config_dir: Path, limit: int = 25, include_self: bool = False
) -> tuple[list[str], str]:
    valid_names = []
    for p in procs:
        if isinstance(p, dict):
            if p.get("is_export") and not p.get("name", "").startswith(("МодульВнеПроцедур", "НовыйМодуль")):
                valid_names.append(p["name"])
        elif isinstance(p, str) and not p.startswith(("МодульВнеПроцедур", "НовыйМодуль")):
            valid_names.append(p)

    if not valid_names:
        return [], "skipped_no_export"

    parts = exclude_file.relative_to(config_dir).parts
    prefix = ""
    if len(parts) >= 2 and parts[0] == "CommonModules":
        prefix = f"{re.escape(parts[1])}\\."
    elif len(parts) >= 4 and parts[-1] == "ManagerModule.bsl" and parts[0] in MANAGER_COLLECTIONS:
        # Экспортные процедуры модуля менеджера вызываются как Обработки.<Имя>.<Процедура>(...)
        prefix = f"{MANAGER_COLLECTIONS[parts[0]]}\\.{re.escape(parts[1])}\\."

    pattern = re.compile(
        r"\b" + prefix + r"(" + "|".join(re.escape(n) for n in valid_names) + r")\s*\(",
        re.IGNORECASE,
    )
    lower_names = tuple(n.lower() for n in valid_names)
    refs = []

    for bsl_file in _get_all_bsl_files(config_dir):
        if bsl_file == exclude_file and not include_self:
            continue
        content = read_text_auto(bsl_file, cache=False)
        content_low = content.lower()
        if not any(n in content_low for n in lower_names):
            continue
        for line_no, line in enumerate(split_lines(content), start=1):
            if line.strip().startswith("//"):
                continue
            if pattern.search(line) and not PROC_START_RE.match(line):
                if bsl_file == exclude_file and _is_comment_or_decl(line):
                    continue
                rel = bsl_file.relative_to(config_dir).as_posix()
                refs.append(f"`{rel}:{line_no}` -> `{line.strip()}`")
                if len(refs) >= limit:
                    return refs, "truncated"
    return refs, "ok" if refs else "not_found"


_NAME_TAG_RE = re.compile(r"<Name>([^<]+)</Name>")


def _is_comment_or_decl(line: str) -> bool:
    s = line.strip()
    return s.startswith("//") or bool(PROC_START_RE.match(line))


def find_local_callers(bsl_path: Path, names: list[str], limit: int = 25) -> tuple[list[str], str]:
    """Вызовы процедур внутри того же модуля (для неэкспортных процедур поиск по другим модулям бессмыслен)."""
    names = [n for n in names if n and not n.startswith(("МодульВнеПроцедур", "НовыйМодуль"))]
    if not names or not bsl_path.exists():
        return [], "skipped_no_names"
    pattern = re.compile(r"(?<![\w.])(" + "|".join(re.escape(n) for n in names) + r")\s*\(", re.IGNORECASE)
    refs = []
    for line_no, line in enumerate(_read_clean_lines(bsl_path), start=1):
        if _is_comment_or_decl(line):
            continue
        if pattern.search(line):
            refs.append(f"`{bsl_path.name}:{line_no}` -> `{line.strip()}`")
            if len(refs) >= limit:
                return refs, "truncated"
    return refs, "ok" if refs else "not_found"


_METADATA_HANDLER_DIRS = (
    ("ScheduledJobs", "Регламентное задание"),
    ("EventSubscriptions", "Подписка на событие"),
)


def find_metadata_handlers(module_rel: str, names: list[str], config_dir: Path) -> list[str]:
    """Экспортные процедуры общих модулей вызываются не только из .bsl: регламентные задания и подписки
    на события хранятся в XML (MethodName / Handler = CommonModule.<Модуль>.<Процедура>)."""
    parts = Path(module_rel).parts
    if len(parts) < 2 or parts[0] != "CommonModules" or not names:
        return []
    mod = parts[1]
    pat = re.compile(
        r"CommonModule\." + re.escape(mod) + r"\.(" + "|".join(re.escape(n) for n in names) + r")\b",
        re.IGNORECASE,
    )
    out = []
    for folder, kind in _METADATA_HANDLER_DIRS:
        d = config_dir / folder
        if not d.exists():
            continue
        for xml_file in sorted(d.glob("*.xml")):
            try:
                text = read_text_auto(xml_file, cache=False)
            except OSError:
                continue
            m = pat.search(text)
            if m:
                out.append(f"[{kind}] `{xml_file.relative_to(config_dir).as_posix()}` -> `{m.group(0)}`")
    return out


def deleted_procedure_names(old_blocks: list[str]) -> list[str]:
    """Имена процедур/функций, объявленных в блоках «Было»."""
    names = []
    for block in old_blocks:
        for ln in block.splitlines():
            ln = ln[2:] if ln.startswith("< ") else ln
            m = PROC_START_RE.match(ln)
            if m:
                names.append(m.group(2))
    return list(dict.fromkeys(names))


def _find_object_xml(parent_dir: Path, obj_name: str) -> Path | None:
    """XML объекта: <имя>.xml; иначе без учёта регистра; иначе по <Name> в первых 4 КБ файла.
    Полный разбор всех XML папки не выполняется (на больших конфигурациях это секунды на вызов)."""
    direct = parent_dir / f"{obj_name}.xml"
    if direct.exists():
        return direct
    if not parent_dir.exists():
        return None
    low = obj_name.lower()
    candidates = sorted(parent_dir.glob("*.xml"))
    for xml_file in candidates:
        if xml_file.stem.lower() == low:
            return xml_file
    for xml_file in candidates[:400]:
        try:
            with open(xml_file, "rb") as fh:
                head = fh.read(4096).decode("utf-8-sig", errors="ignore")
        except OSError:
            continue
        m = _NAME_TAG_RE.search(head)
        if m and m.group(1).strip().lower() == low:
            return xml_file
    return None


def parse_object_metadata(bsl_rel_path: str, config_dir: Path, light: bool = False) -> dict:
    meta = {
        "synonym": "",
        "required_fields": [],
        "registers": [],
        "form_elements": [],
        "form_elements_all": [],
        "form_elements_total": 0,
        "validation_total": 0,
        "proc_ui_bindings": {},
        "validation_checks": [],
    }
    parts = Path(bsl_rel_path).parts
    base_idx = 2 if len(parts) > 2 and parts[0] == "Extensions" else 0
    if len(parts) <= base_idx + 1:
        return meta

    obj_name = parts[base_idx + 1]
    obj_dir = config_dir.joinpath(*parts[: base_idx + 2])
    obj_xml = _find_object_xml(config_dir.joinpath(*parts[: base_idx + 1]), obj_name)

    field_synonyms: dict[str, str] = dict(STANDARD_SYNONYMS)

    if obj_xml is not None and obj_xml.exists():
        try:
            root = ET.parse(obj_xml).getroot()
            obj_node = root[0] if len(root) > 0 else root
            obj_props = next((c for c in obj_node if c.tag.split("}")[-1] == "Properties"), None)
            if obj_props is not None:
                meta["synonym"] = _child_text(obj_props, "Synonym", "item", "content")
                if light:
                    return meta
                reg_records = next((c for c in obj_props if c.tag.split("}")[-1] == "RegisterRecords"), None)
                if reg_records is not None:
                    for item in reg_records.findall(".//{*}Item"):
                        if item.text and item.text.strip():
                            meta["registers"].append(item.text.strip())

            for elem in root.iter():
                tag = elem.tag.split("}")[-1]
                if tag in ("Attribute", "Dimension", "Resource", "TabularSection"):
                    props = next((c for c in elem if c.tag.split("}")[-1] == "Properties"), elem)
                    f_name = _child_text(props, "Name")
                    f_syn = _child_text(props, "Synonym", "item", "content") or f_name
                    fill_val = _child_text(props, "FillChecking")
                    type_el = next((c for c in props if c.tag.split("}")[-1] == "Type"), None)
                    types = [t.text.strip() for t in type_el.findall(".//{*}Type") if t.text and t.text.strip()] if type_el is not None else []

                    if f_name:
                        field_synonyms[f_name] = f_syn

                    if tag == "Attribute" and fill_val == "ShowError":
                        meta["required_fields"].append(
                            f"{f_syn} (`{f_name}`, типы: {', '.join(types)})"
                        )
        except ET.ParseError:
            pass

    if light:
        return meta

    target_form_dir = None
    if "Forms" in parts:
        f_idx = parts.index("Forms")
        if len(parts) > f_idx + 1:
            target_form_dir = config_dir.joinpath(*parts[: f_idx + 2])

    form_xmls = sorted(target_form_dir.rglob("Form.xml")) if target_form_dir else sorted(obj_dir.rglob("Form.xml"))[:3]
    is_form_module = bsl_rel_path.replace("\\", "/").endswith("/Ext/Form/Module.bsl")
    multi_forms = len(form_xmls) > 1
    elem_titles: dict[str, str] = {}

    tracked_tags = (
        "InputField", "CheckBoxField", "Button", "RadioButtonField",
        "Table", "SpreadSheetDocumentField", "LabelField", "Page", "UsualGroup",
        # декорации и прочие поля: код форм обращается к ним по имени (Элементы.ДекорацияХ.Заголовок = …)
        "LabelDecoration", "PictureDecoration", "PictureField", "HTMLDocumentField", "TextDocumentField",
        "FormattedDocumentField", "ProgressBarField", "TrackBarField", "CalendarField", "ChartField",
        "GanttChartField", "PlannerField", "ColumnGroup", "ButtonGroup", "Popup", "Pages",
    )
    # Эти элементы перечисляются даже без заголовка: их заголовок часто задаётся кодом, а имя нужно для проверки обращений.
    always_listed = ("LabelDecoration", "PictureDecoration")
    def add_binding(handler: str, text: str) -> None:
        # Привязки имеют смысл только для модуля самой формы; ключ в нижнем регистре (1С регистр не различает).
        if is_form_module and handler:
            meta["proc_ui_bindings"].setdefault(handler.lower(), []).append(text)

    for f_xml in form_xmls:
        form_tag = f"[{f_xml.parent.parent.name}] " if multi_forms else ""
        placed_cmds: set[str] = set()
        try:
            f_root = ET.parse(f_xml).getroot()
            cmd_titles: dict[str, str] = {}
            cmd_actions: dict[str, str] = {}

            for elem in f_root.iter():
                tag = elem.tag.split("}")[-1]
                if tag == "Attribute":
                    a_name = elem.attrib.get("name", "")
                    t_val = _child_text(elem, "Title", "item", "content")
                    if a_name and t_val:
                        field_synonyms[a_name] = t_val
                elif tag == "Command":
                    c_name = elem.attrib.get("name", "")
                    t_val = _child_text(elem, "Title", "item", "content")
                    act_val = _child_text(elem, "Action")
                    if c_name and t_val:
                        cmd_titles[c_name] = t_val
                    if c_name and act_val:
                        cmd_actions[c_name] = act_val

            form_events = next((c for c in f_root if c.tag.split("}")[-1] == "Events"), None)
            if form_events is not None:
                for ev in form_events:
                    ev_name = ev.attrib.get("name", "")
                    handler = (ev.text or "").strip()
                    if handler:
                        ru_ev = EVENT_SYNONYMS.get(ev_name, ev_name)
                        add_binding(handler, f"событие формы «{ru_ev}»")

            for elem in f_root.iter():
                tag = elem.tag.split("}")[-1]
                if tag in tracked_tags:
                    name_attr = elem.attrib.get("name", "")
                    title = _child_text(elem, "Title", "item", "content")
                    dpath = _child_text(elem, "DataPath")
                    cmd_name = _child_text(elem, "CommandName")

                    short_cmd = cmd_name.split(".")[-1] if cmd_name else ""
                    if not title and short_cmd:
                        title = cmd_titles.get(short_cmd, "")
                    if not title and dpath:
                        title = field_synonyms.get(dpath.split(".")[-1], "")

                    disp_title = f"«{title}»" if title else f"«(без заголовка, {name_attr})»"

                    if name_attr and title:
                        elem_titles[name_attr] = title
                    if short_cmd:
                        placed_cmds.add(short_cmd)
                    if short_cmd and short_cmd in cmd_actions:
                        add_binding(cmd_actions[short_cmd], f"кнопка/команда {disp_title} (`{cmd_name}`)")

                    ev_block = next((c for c in elem if c.tag.split("}")[-1] == "Events"), None)
                    if ev_block is not None:
                        for ev in ev_block:
                            ev_name = ev.attrib.get("name", "")
                            handler = (ev.text or "").strip()
                            if handler:
                                ru_ev = EVENT_SYNONYMS.get(ev_name, ev_name)
                                add_binding(handler, f"событие «{ru_ev}» элемента {disp_title} ({tag})")

                    is_ro = _child_text(elem, "ReadOnly").lower() == "true"
                    is_hidden = _child_text(elem, "Visible").lower() == "false"
                    flags = []
                    if is_ro:
                        flags.append("Только просмотр")
                    if is_hidden:
                        flags.append("Скрыт по умолчанию")
                    flag_mark = f" [{', '.join(flags)}]" if flags else ""

                    if title or dpath or cmd_name or tag in always_listed:
                        ref = f"Путь: `{dpath}`" if dpath else (f"Команда: `{cmd_name}`" if cmd_name else "")
                        suffix = f"{ref}, Имя: `{name_attr}`" if ref else f"Имя: `{name_attr}`"
                        meta["form_elements"].append(f"{form_tag}{tag}: {disp_title}{flag_mark} ({suffix})")

            for c_name, act in cmd_actions.items():
                if c_name not in placed_cmds:
                    add_binding(act, f"команда формы «{cmd_titles.get(c_name, c_name)}» (не размещена кнопкой на форме)")
        except ET.ParseError:
            pass

    bsl_full = config_dir / bsl_rel_path
    if is_form_module and bsl_full.exists():
        for line in _read_clean_lines(bsl_full):
            if line.strip().startswith("//"):
                continue
            m_act = SET_ACTION_RE.search(line)
            if m_act:
                recv, ev_raw, handler = m_act.group(1), m_act.group(2), m_act.group(3)
                ru_ev = EVENT_SYNONYMS.get(ev_raw, ev_raw)
                who = f"«{elem_titles[recv]}» (`{recv}`)" if recv in elem_titles else f"`{recv}`"
                add_binding(handler, f"программно: событие «{ru_ev}» элемента {who}")

    dedup_elements = list(dict.fromkeys(meta["form_elements"]))
    meta["form_elements_all"] = dedup_elements
    meta["form_elements_total"] = len(dedup_elements)
    meta["form_elements"] = dedup_elements[:MAX_FORM_ELEMENTS]

    obj_module = obj_dir / "Ext" / "ObjectModule.bsl"
    if obj_module.exists():
        mod_lines = _read_clean_lines(obj_module)
        cur_proc = ""
        last_hit = (None, -10)
        hits: list[tuple[str, int]] = []
        hit_re = re.compile(r"\b(Отказ\s*=\s*Истина|ВызватьИсключение|СообщитьПользователю)\b", re.IGNORECASE)
        for idx, line in enumerate(mod_lines, start=1):
            m_p = PROC_START_RE.match(line)
            if m_p:
                cur_proc = m_p.group(2)
            elif PROC_END_RE.match(line):
                cur_proc = ""
            if not cur_proc or line.strip().startswith("//"):
                continue
            if cur_proc.lower() not in _VALIDATION_PROCS:
                continue
            if hit_re.search(line):
                if last_hit[0] == cur_proc and idx - last_hit[1] <= 2:
                    last_hit = (cur_proc, idx)
                    continue
                hits.append((cur_proc, idx))
                last_hit = (cur_proc, idx)
        meta["validation_total"] = len(hits)
        for cur_proc, idx in hits[:MAX_VALIDATION_CHECKS]:
            s = max(0, idx - 4)
            e = min(len(mod_lines), idx + 3)
            snippet = " / ".join(ln.strip() for ln in mod_lines[s:e] if ln.strip() and not ln.strip().startswith("//"))
            meta["validation_checks"].append(f"[{cur_proc}, стр. {idx}]: `{snippet}`")

    return meta


# --------------------------------------------------------------------------- привязка аргументов вызова к сигнатуре

def _strip_line_comment(line: str) -> str:
    """Отбрасывает «// …» вне строковых литералов."""
    in_str = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == '"':
            in_str = not in_str
        elif not in_str and ch == "/" and line[i : i + 2] == "//":
            return line[:i]
        i += 1
    return line


def split_args(text: str) -> list[str]:
    """Делит список аргументов по запятым верхнего уровня (учитывает строки «…» и скобки)."""
    args, cur, depth, in_str = [], [], 0, False
    for ch in text:
        if ch == '"':
            in_str = not in_str
        if not in_str:
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
            elif ch == "," and depth == 0:
                args.append("".join(cur))
                cur = []
                continue
        cur.append(ch)
    args.append("".join(cur))
    return args


def _balanced_inside_parens(lines: list[str], line_idx: int, start_col: int, max_lines: int = 14) -> str | None:
    """Текст между скобками, открывающаяся скобка стоит в lines[line_idx][start_col]."""
    depth, in_str, buf = 0, False, []
    for li in range(line_idx, min(len(lines), line_idx + max_lines)):
        line = _strip_line_comment(lines[li])
        for ci in range(start_col if li == line_idx else 0, len(line)):
            ch = line[ci]
            if ch == '"':
                in_str = not in_str
            if not in_str:
                if ch == "(":
                    depth += 1
                    if depth == 1:
                        continue
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        return "".join(buf)
            if depth >= 1:
                buf.append(ch)
        buf.append(" ")
    return None


def parse_signature(lines: list[str], proc_name: str) -> list[dict] | None:
    """Параметры процедуры/функции: имя, по значению, значение по умолчанию (None — не задано)."""
    rx = re.compile(rf"^\s*(?:&[^\n]+\s+)*(?:Асинх\s+)?(?:Процедура|Функция)\s+{re.escape(proc_name)}\s*\(", re.IGNORECASE)
    for idx, line in enumerate(lines):
        m = rx.match(line)
        if m:
            inner = _balanced_inside_parens(lines, idx, m.end() - 1)
            if inner is None:
                return None
            params = []
            for raw in split_args(inner):
                raw = " ".join(raw.split())
                if not raw:
                    continue
                pm = re.match(r"^(Знач\s+)?([\w]+)\s*(?:=\s*(.+))?$", raw, re.IGNORECASE)
                if pm:
                    params.append({"name": pm.group(2), "by_val": bool(pm.group(1)),
                                   "default": pm.group(3).strip() if pm.group(3) else None})
            return params
    return None


def call_args_at(lines: list[str], line_no: int, proc_name: str) -> list[str] | None:
    """Аргументы вызова `proc_name(...)` в строке line_no (вызов может переноситься на следующие строки)."""
    idx = line_no - 1
    if not (0 <= idx < len(lines)):
        return None
    line = _strip_line_comment(lines[idx])
    m = re.search(rf"(?<![\w])(?:[\w]+\.)?{re.escape(proc_name)}\s*\(", line, re.IGNORECASE)
    if not m:
        return None
    inner = _balanced_inside_parens(lines, idx, m.end() - 1)
    if inner is None:
        return None
    return [a.strip() for a in split_args(inner)] if inner.strip() else []


def bind_call(params: list[dict], args: list[str]) -> tuple[list[str], list[str]]:
    """Сопоставляет аргументы параметрам: пропущенный аргумент получает значение по умолчанию из сигнатуры,
    а если его нет — Неопределено. Возвращает (строки привязки, предупреждения)."""
    out, warns = [], []
    for i, p in enumerate(params):
        given = args[i] if i < len(args) else ""
        if given:
            out.append(f"{p['name']} = {given}")
        elif p["default"] is not None:
            how = "пропущен" if i < len(args) else "не передан"
            out.append(f"{p['name']} = {p['default']} ({how} → значение по умолчанию)")
        else:
            how = "пропущен" if i < len(args) else "не передан"
            out.append(f"{p['name']} = Неопределено ({how}, значения по умолчанию нет)")
    if len(args) > len(params):
        warns.append(f"аргументов {len(args)}, а параметров {len(params)}")
    return out, warns


# --------------------------------------------------------------------------- паспорт объекта, схемы компоновки, макеты

def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _kids(elem: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in elem if _local(c.tag) == name]


def _kid(elem: ET.Element, name: str) -> ET.Element | None:
    return next((c for c in elem if _local(c.tag) == name), None)


def _xsi_type(elem: ET.Element) -> str:
    for k, v in elem.attrib.items():
        if k.endswith("}type") or k == "type":
            return v
    return ""


def _title_ru(elem: ET.Element, tag: str = "title") -> str:
    node = _kid(elem, tag)
    if node is None:
        return ""
    for c in node.iter():
        if _local(c.tag) == "content" and (c.text or "").strip():
            return c.text.strip()
    return (node.text or "").strip()


def _filter_lines(node: ET.Element | None) -> list[str]:
    """Условия отбора СКД: `Поле Сравнение Значение` (вложенные группы раскрываются)."""
    if node is None:
        return []
    out: list[str] = []
    for it in node.iter():
        if _local(it.tag) != "item" or _kid(it, "left") is None:
            continue
        left = _kid(it, "left")
        right = _kid(it, "right")
        rtxt = (right.text or "").strip() if right is not None else ""
        use = _child_text(it, "use")
        out.append(f"{(left.text or '').strip()} {_child_text(it, 'comparisonType')} {rtxt}".strip()
                   + (" [отключено]" if use == "false" else ""))
    return out


def parse_dcs(xml_path: Path) -> dict | None:
    """Схема компоновки данных (Template.xml отчёта): наборы с запросами, связи, вычисляемые поля, итоги, параметры, варианты."""
    try:
        root = ET.parse(xml_path).getroot()
    except (ET.ParseError, OSError):
        return None
    if _local(root.tag) != "DataCompositionSchema":
        return None
    out: dict = {"datasets": [], "links": [], "calculated": [], "totals": [], "parameters": [], "variants": []}

    def add_dataset(ds: ET.Element, parent: str = "") -> None:
        name = (_child_text(ds, "name") or "").strip()
        query = _kid(ds, "query")
        fields = []
        for f in _kids(ds, "field"):
            dp = _child_text(f, "dataPath")
            if dp:
                fields.append((dp, _title_ru(f)))
        out["datasets"].append({
            "name": f"{parent}{name}", "type": _xsi_type(ds),
            "query": (query.text or "").strip() if query is not None else "",
            "fields": fields,
        })
        for sub in _kids(ds, "item"):
            add_dataset(sub, f"{parent}{name} / ")

    for ds in _kids(root, "dataSet"):
        add_dataset(ds)
    for ln in _kids(root, "dataSetLink"):
        out["links"].append((_child_text(ln, "sourceDataSet"), _child_text(ln, "sourceExpression"),
                             _child_text(ln, "destinationDataSet"), _child_text(ln, "destinationExpression")))
    for cf in _kids(root, "calculatedField"):
        out["calculated"].append((_child_text(cf, "dataPath"), _child_text(cf, "expression"), _title_ru(cf)))
    for tf in _kids(root, "totalField"):
        out["totals"].append((_child_text(tf, "dataPath"), _child_text(tf, "expression")))
    for pr in _kids(root, "parameter"):
        value = _kid(pr, "value")
        out["parameters"].append((_child_text(pr, "name"), _title_ru(pr),
                                  (value.text or "").strip() if value is not None else "", _child_text(pr, "expression")))
    for sv in _kids(root, "settingsVariant"):
        settings = _kid(sv, "settings")
        groupings: list[str] = []
        selected: list[str] = []

        def walk(node: ET.Element, depth: int) -> None:
            for it in _kids(node, "item"):
                if _xsi_type(it).endswith("StructureItemGroup"):
                    gi = _kid(it, "groupItems")
                    fields = [(_child_text(g, "field") or "(детальные записи)") for g in _kids(gi, "item")] if gi is not None else []
                    groupings.append(f"уровень {depth}: {', '.join(fields) if fields else '(детальные записи)'}")
                    walk(it, depth + 1)
                else:
                    walk(it, depth)

        if settings is not None:
            walk(settings, 1)
            sel = _kid(settings, "selection")
            if sel is not None:
                selected = [x for x in (_child_text(i, "field") for i in _kids(sel, "item")) if x]
        order, filters, data_params, appearance = [], [], [], []
        if settings is not None:
            od = _kid(settings, "order")
            if od is not None:
                for it in _kids(od, "item"):
                    f = _child_text(it, "field")
                    order.append(f"{f or '(авто)'} ({_child_text(it, 'orderType') or 'Asc'})")
            filters = _filter_lines(_kid(settings, "filter"))
            dp = _kid(settings, "dataParameters")
            if dp is not None:
                for it in _kids(dp, "item"):
                    val = _kid(it, "value")
                    vtxt = (val.text or "").strip() if val is not None else ""
                    nil = val is not None and any(k.endswith("}nil") and v == "true" for k, v in val.attrib.items())
                    use = _child_text(it, "use")
                    data_params.append(f"{_child_text(it, 'parameter')} = {vtxt if vtxt and not nil else '(не задано)'}"
                                       + (" [не используется]" if use == "false" else "")
                                       + (" [доступно пользователю]" if _child_text(it, "userSettingID") else ""))
            ca = _kid(settings, "conditionalAppearance")
            if ca is not None:
                for it in _kids(ca, "item"):
                    sel = _kid(it, "selection")
                    fields = [_child_text(x, "field") for x in _kids(sel, "item")] if sel is not None else []
                    conds = _filter_lines(_kid(it, "filter"))
                    ap = _kid(it, "appearance")
                    params = []
                    if ap is not None:
                        for x in _kids(ap, "item"):
                            v = _kid(x, "value")
                            params.append(f"{_child_text(x, 'parameter')} = {(v.text or '').strip() if v is not None else ''}")
                    appearance.append(f"поля: {', '.join(f for f in fields if f) or 'все'}; условие: {'; '.join(conds) or 'без условия'}; "
                                      f"оформление: {', '.join(params) or '—'}")
        out["variants"].append({"name": _child_text(sv, "name"), "title": _title_ru(sv, "presentation"),
                                "groupings": groupings, "selected": selected, "order": order, "filters": filters,
                                "data_parameters": data_params, "appearance": appearance})
    return out


def format_dcs(d: dict, max_query_lines: int = 1500) -> list[str]:
    lines: list[str] = []
    for ds in d["datasets"]:
        lines.append(f"### Набор данных `{ds['name']}` ({ds['type'] or 'тип не указан'})")
        if ds["query"]:
            q = ds["query"].split("\n")
            lines.append("```sql")
            lines.extend(q[:max_query_lines])
            if len(q) > max_query_lines:
                lines.append(f"... [запрос усечён: {len(q)} строк]")
            lines.append("```")
        if ds["fields"]:
            lines.append("Поля: " + "; ".join(f"`{p}`" + (f" «{t}»" if t else "") for p, t in ds["fields"][:60]))
    if d["links"]:
        lines.append("### Связи наборов")
        lines.extend(f"- `{a}`.{b} = `{c}`.{e}" for a, b, c, e in d["links"])
    if d["calculated"]:
        lines.append("### Вычисляемые поля")
        lines.extend(f"- `{p}` = {e}" + (f" «{t}»" if t else "") for p, e, t in d["calculated"])
    if d["totals"]:
        lines.append("### Ресурсы (итоги)")
        lines.extend(f"- `{p}`: {e}" for p, e in d["totals"])
    if d["parameters"]:
        lines.append("### Параметры")
        for n, t, v, e in d["parameters"]:
            lines.append(f"- `{n}`" + (f" «{t}»" if t else "") + (f" = {v}" if v else "") + (f" (выражение: {e})" if e else ""))
    if d["variants"]:
        lines.append("### Варианты настроек")
        for v in d["variants"]:
            lines.append(f"- `{v['name']}`" + (f" «{v['title']}»" if v["title"] else ""))
            if v["selected"]:
                lines.append(f"  - Выводимые поля: {', '.join(v['selected'][:40])}")
            lines.extend(f"  - Группировка, {g}" for g in v["groupings"])
            lines.append("  - Сортировка: " + (", ".join(v["order"]) if v["order"] else "не задана"))
            if v["filters"]:
                lines.append("  - Отбор: " + "; ".join(v["filters"]))
            if v["data_parameters"]:
                lines.append("  - Значения параметров в варианте: " + "; ".join(v["data_parameters"]))
            lines.append("  - Условное оформление: " + ("" if v["appearance"] else "не задано"))
            lines.extend(f"    - {a}" for a in v["appearance"])
    return lines


def parse_spreadsheet_areas(xml_path: Path) -> list[str] | None:
    """Именованные области табличного макета (печатные формы). None — файл не табличный документ."""
    try:
        root = ET.parse(xml_path).getroot()
    except (ET.ParseError, OSError):
        return None
    if _local(root.tag) != "document":
        return None
    areas = []
    for el in root.iter():
        if _local(el.tag) == "namedItem":
            nm = _child_text(el, "name")
            if nm and nm not in areas:
                areas.append(nm)
    return areas


_PASSPORT_SKIP = {
    "Name", "Synonym", "Comment", "ObjectPresentation", "ExtendedObjectPresentation", "ListPresentation",
    "ExtendedListPresentation", "Explanation", "ExplanationText", "UUID",
}
_CHILD_FLAGS = ("Indexing", "FillChecking", "DenyIncompleteValues", "Master", "MainFilter", "Use", "Mask")


def _type_summary(props: ET.Element) -> str:
    t = _kid(props, "Type")
    if t is None:
        return ""
    names = [(c.text or "").strip().replace("cfg:", "") for c in t.iter() if _local(c.tag) == "Type" and (c.text or "").strip()]
    q = {_local(c.tag): (c.text or "").strip() for c in t.iter() if _local(c.tag) in
         ("Digits", "FractionDigits", "AllowedSign", "Length", "AllowedLength", "DateFractions")}
    base = ", ".join(names) if names else "?"
    if "Digits" in q:
        base += f" {q['Digits']}.{q.get('FractionDigits', '0')}" + (f", знак: {q['AllowedSign']}" if q.get("AllowedSign") else "")
    elif "Length" in q:
        base += f" длина {q['Length']}" + (f" ({q['AllowedLength']})" if q.get("AllowedLength") else "")
    elif "DateFractions" in q:
        base += f" ({q['DateFractions']})"
    return base


def _child_object_line(el: ET.Element) -> str:
    props = _kid(el, "Properties")
    if props is None:
        return ""
    name = _child_text(props, "Name")
    parts = [p for p in (_type_summary(props),) if p]
    flags = []
    for f in _CHILD_FLAGS:
        v = _child_text(props, f)
        if v and v not in ("DontCheck", "DontIndex", "false", "Auto", "DontUse"):
            flags.append(f"{f}={v}")
    return f"`{name}`" + (f" ({'; '.join(parts + flags)})" if parts or flags else "")


def object_passport(ru_type: str, name: str, config_dir: Path) -> dict | None:
    """Свойства и структура объекта метаданных из его XML (без привязки к конкретным тегам: скаляры выводятся как есть)."""
    folder = META_TYPE_MAP.get(ru_type)
    if not folder:
        return None
    xml = _find_object_xml(config_dir / folder, name)
    if xml is None or not xml.exists():
        return None
    try:
        root = ET.parse(xml).getroot()
    except ET.ParseError:
        return None
    obj = root[0] if len(root) else root
    props = _kid(obj, "Properties")
    scalars, lists = [], []
    if props is not None:
        for c in props:
            tag = _local(c.tag)
            if tag in _PASSPORT_SKIP:
                continue
            kids = list(c)
            if not kids and (c.text or "").strip():
                scalars.append(f"{tag} = {c.text.strip()}")
            elif kids and all(not list(k) and (k.text or "").strip() for k in kids) and len(kids) <= 12:
                lists.append(f"{tag}: " + ", ".join(k.text.strip() for k in kids))
    sections: dict[str, list[str]] = {}
    child = _kid(obj, "ChildObjects")
    templates: list[str] = []
    if child is not None:
        for el in child:
            kind = _local(el.tag)
            if kind in ("Attribute", "Dimension", "Resource"):
                sections.setdefault({"Attribute": "Реквизиты", "Dimension": "Измерения", "Resource": "Ресурсы"}[kind], []).append(_child_object_line(el))
            elif kind == "TabularSection":
                tp = _kid(el, "Properties")
                tname = _child_text(tp, "Name") if tp is not None else ""
                inner = _kid(el, "ChildObjects")
                cols = [_child_object_line(a) for a in _kids(inner, "Attribute")] if inner is not None else []
                sections.setdefault("Табличные части", []).append(f"`{tname}`: " + ", ".join(cols))
            elif kind in ("Form", "Command", "Template"):
                ep = _kid(el, "Properties")
                nm = (_child_text(ep, "Name") if ep is not None else "") or (el.text or "").strip()
                sections.setdefault({"Form": "Формы", "Command": "Команды", "Template": "Макеты"}[kind], []).append(f"`{nm}`")
                if kind == "Template":
                    templates.append(nm)
    obj_dir = config_dir / folder / name
    tmpl_info = []
    for tname in templates:
        txml = obj_dir / "Templates" / tname / "Ext" / "Template.xml"
        if not txml.exists():
            tmpl_info.append(f"`{tname}`: файл Template.xml не найден (двоичный или иной макет)")
            continue
        dcs = parse_dcs(txml)
        if dcs is not None:
            tmpl_info.append(f"`{tname}`: схема компоновки данных (наборов: {len(dcs['datasets'])}); содержимое — ниже")
            continue
        areas = parse_spreadsheet_areas(txml)
        tmpl_info.append(f"`{tname}`: табличный макет" + (f", именованные области: {', '.join(areas)}" if areas else ""))
    help_info = ""
    if ru_type in ("Отчет", "Обработка"):
        hp = obj_dir / "Ext" / "Help" / "ru.html"
        if hp.exists():
            txt = " ".join(re.sub(r"<[^>]+>", " ", read_text_auto(hp, cache=False)).split())
            help_info = f"есть ({len(txt)} символов): «{txt[:700]}{'…' if len(txt) > 700 else ''}»"
        else:
            help_info = "файл справки `Ext/Help/ru.html` в выгрузке не найден"
    return {"kind": ru_type, "name": name, "xml": xml, "scalars": scalars, "lists": lists, "sections": sections, "help": help_info,
            "templates": tmpl_info, "dcs_templates": [t for t in templates if (obj_dir / "Templates" / t / "Ext" / "Template.xml").exists()
                                                       and parse_dcs(obj_dir / "Templates" / t / "Ext" / "Template.xml") is not None]}


def format_passport(p: dict, max_scalars: int = 60) -> list[str]:
    lines = [f"## Паспорт объекта `{p['kind']}.{p['name']}`"]
    if p["scalars"]:
        sc = p["scalars"][:max_scalars]
        lines.append("Свойства: " + "; ".join(sc) + (f"; … (ещё {len(p['scalars']) - len(sc)})" if len(p["scalars"]) > len(sc) else ""))
    lines.extend(p["lists"])
    for title, items in p["sections"].items():
        if title == "Макеты":
            continue
        lines.append(f"{title}: " + ("; ".join(items) if title != "Табличные части" else " | ".join(items)))
    if p["templates"]:
        lines.append("Макеты: " + "; ".join(p["templates"]))
    if p.get("help"):
        lines.append("Справка: " + p["help"])
    return lines


def role_rights(name: str, config_dir: Path) -> list[tuple[str, list[str]]] | None:
    """Права роли из Roles/<Имя>/Ext/Rights.xml: [(объект, [включённые права])]. None — файл не найден."""
    xml = config_dir / "Roles" / name / "Ext" / "Rights.xml"
    if not xml.exists():
        return None
    try:
        root = ET.parse(xml).getroot()
    except ET.ParseError:
        return None
    out = []
    for obj in _kids(root, "object"):
        rights = [_child_text(r, "name") for r in _kids(obj, "right") if _child_text(r, "value") == "true"]
        if rights:
            out.append((_child_text(obj, "name"), rights))
    return out


def format_role_rights(name: str, rights: list[tuple[str, list[str]]], limit: int = 60) -> list[str]:
    lines = [f"## Права роли `Роль.{name}` (включённые; объектов: {len(rights)})"]
    lines.extend(f"- `{obj}`: {', '.join(r)}" for obj, r in rights[:limit])
    if len(rights) > limit:
        lines.append(f"- ... [показано {limit} из {len(rights)} объектов]")
    return lines
