# -*- coding: utf-8 -*-
"""
gedcom_utils.py — общий парсер GEDCOM для app.py и extract_data.py.
"""
import re

MONTHS = {
    "JAN": "января", "FEB": "февраля", "MAR": "марта", "APR": "апреля",
    "MAY": "мая", "JUN": "июня", "JUL": "июля", "AUG": "августа",
    "SEP": "сентября", "OCT": "октября", "NOV": "ноября", "DEC": "декабря",
}
MONTHS_NOM = {
    "JAN": "январь", "FEB": "февраль", "MAR": "март", "APR": "апрель",
    "MAY": "май", "JUN": "июнь", "JUL": "июль", "AUG": "август",
    "SEP": "сентябрь", "OCT": "октябрь", "NOV": "ноябрь", "DEC": "декабрь",
}
PREFIXES = {"ABT": "около", "BEF": "до", "AFT": "после", "EST": "примерно", "CAL": "примерно"}


def read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def format_date(d):
    if not d:
        return "неизвестно"
    d = re.sub(r"@#D[A-Z]+@", "", d).strip()
    prefix = ""
    for k, v in PREFIXES.items():
        if d.upper().startswith(k):
            prefix = v + " "
            d = d[len(k):].strip()
            break
    parts = d.split()
    if len(parts) == 3 and parts[1].upper() in MONTHS:
        return f"{prefix}{int(parts[0])} {MONTHS[parts[1].upper()]} {parts[2]} г."
    if len(parts) == 2 and parts[0].upper() in MONTHS_NOM:
        return f"{prefix}{MONTHS_NOM[parts[0].upper()]} {parts[1]} г."
    if len(parts) == 1 and parts[0].isdigit():
        return f"{prefix}{parts[0]} г."
    return prefix + d.lower()


def split_name(raw):
    s = re.sub(r'["\']', "", raw).strip()
    if "/" in s:
        parts = [p.strip() for p in s.split("/")]
        name = (parts[0] + " " + (parts[1] if len(parts) > 1 else "")).strip()
        rest = "/".join(parts[2:]).strip()
        if rest:
            name = f"{name} ({rest})"
        s = name
    s = re.sub(r"\(+", "(", s)
    s = re.sub(r"\)+", ")", s)
    s = s.replace("/", "").strip()
    s = re.sub(r"^[\?\.\s]+", "", s).strip()
    if not s or re.fullmatch(r"[\.\?\s]+", s):
        return "неизвестно"
    return s


def parse_gedcom(path):
    people, families = {}, {}
    cur, cur_type, ctx = None, None, None
    for line in read_text(path).splitlines():
        m = re.match(r"^(\d+)\s+(.*)$", line.strip())
        if not m:
            continue
        level, rest = int(m.group(1)), m.group(2)
        if level == 0:
            mm = re.match(r"^@(.+)@\s+(\w+)\s*$", rest)
            if mm:
                rid = "@" + mm.group(1) + "@"
                cur_type = mm.group(2)
                if cur_type == "INDI":
                    cur = people.setdefault(rid, {"names": [], "birt_date": "", "birt_place": "",
                                                  "deat_date": "", "deat_place": "", "sex": ""})
                elif cur_type == "FAM":
                    cur = families.setdefault(rid, {"husb": [], "wife": [], "chil": []})
                else:
                    cur = None
            else:
                cur, cur_type = None, None
            ctx = None
            continue
        if cur is None:
            continue
        tm = re.match(r"^(\w+)\s*(.*)$", rest)
        tag, value = tm.group(1), tm.group(2).strip()
        if level == 1:
            ctx = tag if tag in ("NAME", "BIRT", "DEAT", "SEX", "HUSB", "WIFE", "CHIL") else None
            if cur_type == "INDI" and tag == "NAME" and value:
                cur["names"].append(value)
            elif cur_type == "INDI" and tag == "SEX":
                cur["sex"] = value
            elif cur_type == "FAM" and tag in ("HUSB", "WIFE", "CHIL") and value:
                cur[tag.lower()].append(value)
        elif level == 2 and cur_type == "INDI" and ctx in ("BIRT", "DEAT"):
            key = "birt" if ctx == "BIRT" else "deat"
            if tag == "DATE":
                cur[key + "_date"] = value
            elif tag == "PLAC":
                cur[key + "_place"] = value
    return people, families


def build_graph(people, families):
    def name_of(pid):
        rec = people.get(pid)
        if not rec or not rec["names"]:
            return "неизвестный"
        return split_name(rec["names"][0])

    name_counts = {}
    for pid in people:
        n = name_of(pid)
        name_counts[n] = name_counts.get(n, 0) + 1

    graph = {}
    people_list = []
    for pid, rec in people.items():
        name = name_of(pid)
        if name_counts[name] > 1:
            name = f"{name} (ID {pid})"

        b_date = format_date(rec["birt_date"])
        b_place = rec["birt_place"] or "неизвестно"
        d_date = format_date(rec["deat_date"]) if (rec["deat_date"] or rec["deat_place"]) else "неизвестно"
        d_place = rec["deat_place"] or "неизвестно"

        parents, spouses, children = [], [], []
        for fid, fam in families.items():
            if pid in fam["chil"]:
                parents += [name_of(p) for p in fam["husb"] + fam["wife"]]
            if pid in fam["husb"] or pid in fam["wife"]:
                spouses += [name_of(p) for p in fam["husb"] + fam["wife"] if p != pid]
                children += [name_of(c) for c in fam["chil"]]

        parents_str = ", ".join(dict.fromkeys(parents)) or "неизвестно"
        spouses_str = ", ".join(dict.fromkeys(spouses)) or "неизвестно"
        children_str = ", ".join(dict.fromkeys(children)) or "неизвестно"

        graph[name] = {
            "parents": parents_str, "children": children_str, "spouses": spouses_str,
            "birth_date": b_date, "birth_place": b_place,
            "death_date": d_date, "death_place": d_place,
            "sex": rec.get("sex", ""),
            "raw": (
                f"👤 {name}. Рождение: {b_date}, Место: {b_place}. "
                f"Смерть: {d_date}, Место: {d_place}. Родители: {parents_str}. "
                f"Супруги: {spouses_str}. Дети: {children_str}."
            )
        }
        people_list.append(graph[name]["raw"])

    return people_list, graph


def validate_graph(graph):
    warnings = []

    def year(s):
        m = re.search(r"\d{4}", s or "")
        return int(m.group(0)) if m else None

    for name, d in graph.items():
        py = year(d.get("birth_date"))
        if py is None or d.get("children") == "неизвестно":
            continue
        for child in [c.strip() for c in d["children"].split(",")]:
            if child not in graph:
                continue
            cy = year(graph[child].get("birth_date"))
            if cy and (cy < py or cy - py < 12):
                warnings.append(f"⚠️ {name} ({py}) и ребёнок {child} ({cy}): разница {cy - py} лет")
    return warnings


# ==================== ФАМИЛИИ И ВЕТКИ ====================

def normalize_surname(s):
    """Склоняет фамилию к мужскому варианту (для русских окончаний)."""
    if not s:
        return ""
    s = s.strip("(),.")
    if not s or s == "неизвестно":
        return ""
    if s.endswith("ая"):
        return s[:-2] + "ий"
    if s.endswith("яя"):
        return s[:-2] + "ий"
    if s.endswith("ова"):
        return s[:-1]
    if s.endswith("ева"):
        return s[:-1]
    if s.endswith("ина"):
        return s[:-1]
    if s.endswith("ына"):
        return s[:-1]
    if s.endswith("ская"):
        return s[:-4] + "ский"
    if s.endswith("цкая"):
        return s[:-4] + "цкий"
    if s.endswith("а"):
        return s[:-1]
    if s.endswith("я"):
        return s[:-1] + "ь"
    return s


def _extract_surnames_from_name(name):
    """
    Возвращает (основная, девичья).
    'Чистякова (Логачева)' -> ('Чистякова', 'Логачева')
    'Агафия Ивановна Толокнова' -> ('Толокнова', None)
    """
    m = re.search(r"\(([^()]+)\)", name)
    devichya = None
    if m:
        inner = m.group(1).strip()
        if not inner.startswith("ID ") and not inner.startswith("@"):
            words = [w for w in inner.split() if w.strip("(),.")]
            if words:
                devichya = words[-1].strip("(),.")
    parts = name.replace("(ID", " (ID").split()
    parts = [p for p in parts if not p.startswith("@") and p not in ("(ID", "ID")]
    main = parts[-1].strip("(),.") if parts else ""
    return main, devichya


def get_surname(name):
    """Основная фамилия: приоритет — девичья в скобках, иначе последний токен."""
    main, devichya = _extract_surnames_from_name(name)
    return devichya or main or "Без фамилии"


def _raw_surname(name):
    main, _ = _extract_surnames_from_name(name)
    return main


def _parent_names(graph, name):
    d = graph.get(name, {})
    val = d.get("parents", "неизвестно")
    if not val or val == "неизвестно":
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


def _find_father_mother(graph, name):
    """Пытается определить отца и мать по полу/порядку родителей."""
    parents = _parent_names(graph, name)
    father = mother = None
    for p in parents:
        sex = graph.get(p, {}).get("sex", "")
        if sex == "M" and not father:
            father = p
        elif sex == "F" and not mother:
            mother = p
    if not father and parents:
        father = parents[0]
    if not mother and len(parents) > 1:
        mother = parents[1]
    return father, mother


def _collect_descendants(graph, root_name):
    """Все потомки по крови/браку (BFS по родителям/детям/супругам), ограниченно."""
    if root_name not in graph:
        return {root_name}
    visited = {root_name}
    queue = [root_name]
    while queue:
        node = queue.pop(0)
        d = graph.get(node, {})
        for key in ("parents", "children", "spouses"):
            val = d.get(key, "неизвестно")
            if not val or val == "неизвестно":
                continue
            for conn in [x.strip() for x in val.split(",")]:
                if conn in graph and conn not in visited:
                    visited.add(conn)
                    queue.append(conn)
    return visited


def collect_lineage(graph, root_name):
    """Совместимость со старым именем."""
    return _collect_descendants(graph, root_name)


def split_into_branches(graph, min_branch_size=1, max_branches=9999):
    """
    Одна ветка = одна мужская фамилия.
    - Мужские и женские варианты объединяются (normalize_surname).
    - Замужние женщины с фамилией без отдельной ветки остаются в девичьей ветке.
    - Если фамилия пустая/неизвестна — берём у отца, иначе у матери.
    """
    # 1. Собираем все "сырые" фамилии и их мужские эквиваленты
    raw_to_male = {}
    for name in graph:
        main, dev = _extract_surnames_from_name(name)
        for s in (main, dev):
            if s:
                raw_to_male[s] = normalize_surname(s)

    # 2. Какие мужские фамилии вообще существуют в графе?
    existing_branches = set(raw_to_male.values())

    def resolve_surname(name, depth=0):
        if depth > 5:
            return "Без фамилии"
        main, dev = _extract_surnames_from_name(name)
        sex = graph.get(name, {}).get("sex", "")

        # Если у женщины есть девичья фамилия — она приоритетна (кровная ветка)
        if dev:
            return normalize_surname(dev)

        # Если фамилия основная известна
        if main and main != "неизвестно":
            male_main = normalize_surname(main)
            # Если это женщина замужем, а мужская фамилия мужа НЕ образует
            # отдельную ветку — оставляем в девичьей (если она есть)
            if sex == "F":
                # ищем супруга и его фамилию
                spouses = graph.get(name, {}).get("spouses", "неизвестно")
                if spouses and spouses != "неизвестно":
                    # девичья уже обработана выше; если её нет — пробуем фамилию отца
                    father, mother = _find_father_mother(graph, name)
                    if father:
                        f_main, _ = _extract_surnames_from_name(father)
                        if f_main and f_main != "неизвестно":
                            return normalize_surname(f_main)
                    if mother:
                        m_main, m_dev = _extract_surnames_from_name(mother)
                        ms = m_dev or m_main
                        if ms and ms != "неизвестно":
                            return normalize_surname(ms)
            return male_main

        # Фамилия пустая -> идём к отцу, потом к матери
        father, mother = _find_father_mother(graph, name)
        if father:
            s = resolve_surname(father, depth + 1)
            if s != "Без фамилии":
                return s
        if mother:
            s = resolve_surname(mother, depth + 1)
            if s != "Без фамилии":
                return s

        return "Без фамилии"

    # 3. Распределяем по веткам
    branches = {}
    for name in graph:
        sn = resolve_surname(name)
        branches.setdefault(sn, set()).add(name)

    return branches


def build_branch_context(graph, branch_names, branch_title, source_name="GEDCOM"):
    places = set()
    years = []
    for name in branch_names:
        d = graph[name]
        for key in ("birth_place", "death_place"):
            if d.get(key) and d[key] != "неизвестно":
                places.add(d[key])
        for key in ("birth_date", "death_date"):
            m = re.search(r"\d{4}", d.get(key, "") or "")
            if m:
                years.append(int(m.group(0)))
    year_min = min(years) if years else "?"
    year_max = max(years) if years else "?"

    lines = []
    lines.append("# ГЕНЕАЛОГИЧЕСКАЯ ВЕТКА: " + branch_title)
    lines.append(f"Источник: {source_name}")
    lines.append(f"Персон в ветке: {len(branch_names)}")
    lines.append(f"Диапазон лет: {year_min}–{year_max}")
    lines.append("")
    lines.append("## ИНСТРУКЦИЯ ДЛЯ НЕЙРОСЕТИ")
    lines.append(
        "Ты — генеалогический ассистент. Используй ТОЛЬКО данные ниже. "
        "Если информации нет — скажи «в данных нет этой информации». "
        "Не выдумывай факты, даты и родственников. "
        "При ответе указывай: имя, годы жизни, место, и как человек связан с другими "
        "(родители / супруг / дети). Если имя встречается несколько раз — уточняй по году рождения."
    )
    lines.append("")
    lines.append("## ГЕОГРАФИЯ (места в этой ветке)")
    for p in sorted(places):
        lines.append(f"- {p}")
    lines.append("")
    lines.append("## КАРТОЧКИ ПЕРСОН")
    lines.append("")

    for name in sorted(branch_names):
        d = graph[name]
        lines.append(f"### {name}")
        lines.append(f"- Рождение: {d.get('birth_date', 'неизвестно')}")
        lines.append(f"- Место рождения: {d.get('birth_place', 'неизвестно')}")
        lines.append(f"- Смерть: {d.get('death_date', 'неизвестно')}")
        lines.append(f"- Место смерти: {d.get('death_place', 'неизвестно')}")
        lines.append(f"- Родители: {d.get('parents', 'неизвестно')}")
        lines.append(f"- Супруг(а): {d.get('spouses', 'неизвестно')}")
        lines.append(f"- Дети: {d.get('children', 'неизвестно')}")

        py = re.search(r"\d{4}", d.get("birth_date", "") or "")
        cyears = []
        if d.get("children") and d["children"] != "неизвестно":
            for c in d["children"].split(","):
                c = c.strip()
                if c in graph:
                    m = re.search(r"\d{4}", graph[c].get("birth_date", "") or "")
                    if m:
                        cyears.append(int(m.group(0)))
        if py and cyears and min(cyears) < int(py.group(0)):
            lines.append("- ⚠️ АНОМАЛИЯ: год рождения позже рождения детей — проверьте дату")
        lines.append("")

    lines.append("## СВЯЗИ (граф родства внутри ветки)")
    for name in sorted(branch_names):
        d = graph[name]
        lines.append(
            f"- {name} -> родители: {d.get('parents','—')}; "
            f"супруги: {d.get('spouses','—')}; дети: {d.get('children','—')}"
        )
    lines.append("")
    return "\r\n".join(lines)
