# -*- coding: utf-8 -*-
"""
gedcom_utils.py — общий парсер GEDCOM для app.py и extract_data.py.
Ветки: от древнейшего родоначальника фамилии вниз по семьям (FAM),
с включением супругов на каждом уровне (как дерево Familio).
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
                                                  "deat_date": "", "deat_place": "", "sex": "",
                                                  "famc": [], "fams": []})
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
            ctx = tag if tag in ("NAME", "BIRT", "DEAT", "SEX", "HUSB", "WIFE", "CHIL", "FAMC", "FAMS") else None
            if cur_type == "INDI" and tag == "NAME" and value:
                cur["names"].append(value)
            elif cur_type == "INDI" and tag == "SEX":
                cur["sex"] = value
            elif cur_type == "INDI" and tag == "FAMC":
                cur["famc"].append(value)
            elif cur_type == "INDI" and tag == "FAMS":
                cur["fams"].append(value)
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
    # обратный индекс: pid -> name
    pid_to_name = {pid: name_of(pid) for pid in people}

    for pid, rec in people.items():
        name = pid_to_name[pid]
        if name_counts[name] > 1:
            name = f"{name} (ID {pid})"

        b_date = format_date(rec["birt_date"])
        b_place = rec["birt_place"] or "неизвестно"
        d_date = format_date(rec["deat_date"]) if (rec["deat_date"] or rec["deat_place"]) else "неизвестно"
        d_place = rec["deat_place"] or "неизвестно"

        # родители: через FAMC -> fam -> husb/wife
        parents = []
        for fid in rec.get("famc", []):
            fam = families.get(fid)
            if fam:
                for p in fam["husb"] + fam["wife"]:
                    if p in pid_to_name:
                        parents.append(pid_to_name[p])

        # супруги и дети: через FAMS -> fam -> wife/husb и chil
        spouses, children = [], []
        for fid in rec.get("fams", []):
            fam = families.get(fid)
            if fam:
                for p in fam["husb"] + fam["wife"]:
                    if p != pid and p in pid_to_name:
                        spouses.append(pid_to_name[p])
                for c in fam["chil"]:
                    if c in pid_to_name:
                        children.append(pid_to_name[c])

        # дополнительно: если GEDCOM записал ребёнка в FAM без FAMC
        for fid, fam in families.items():
            if pid in fam["husb"] or pid in fam["wife"]:
                for c in fam["chil"]:
                    if c in pid_to_name and pid_to_name[c] not in children:
                        children.append(pid_to_name[c])
                for p in fam["husb"] + fam["wife"]:
                    if p != pid and p in pid_to_name and pid_to_name[p] not in spouses:
                        spouses.append(pid_to_name[p])

        parents_str = ", ".join(dict.fromkeys(parents)) or "неизвестно"
        spouses_str = ", ".join(dict.fromkeys(spouses)) or "неизвестно"
        children_str = ", ".join(dict.fromkeys(children)) or "неизвестно"

        graph[name] = {
            "parents": parents_str, "children": children_str, "spouses": spouses_str,
            "birth_date": b_date, "birth_place": b_place,
            "death_date": d_date, "death_place": d_place,
            "sex": rec.get("sex", ""),
            "famc": rec.get("famc", []),
            "fams": rec.get("fams", []),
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


# ==================== ФАМИЛИИ ====================

def normalize_surname(s):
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
    main, dev = _extract_surnames_from_name(name)
    return dev or main or "Без фамилии"


def _parent_names(graph, name):
    d = graph.get(name, {})
    val = d.get("parents", "неизвестно")
    if not val or val == "неизвестно":
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


def _children_names(graph, name):
    d = graph.get(name, {})
    val = d.get("children", "неизвестно")
    if not val or val == "неизвестно":
        return []
    return [x.strip() for x in val.split(",")]


def _spouse_names(graph, name):
    d = graph.get(name, {})
    val = d.get("spouses", "неизвестно")
    if not val or val == "неизвестно":
        return []
    return [x.strip() for x in val.split(",")]


def _birth_year(graph, name):
    m = re.search(r"\d{4}", graph.get(name, {}).get("birth_date", "") or "")
    return int(m.group(0)) if m else None


# ==================== ВЕТКИ ====================

def split_into_branches(graph, min_branch_size=1, max_branches=9999):
    """
    Ветка = родоначальник + супруги + все нисходящие потомки + супруги на каждом уровне.
    """
    surname_groups = {}
    for name in graph:
        main, dev = _extract_surnames_from_name(name)
        for s in (main, dev):
            if not s:
                continue
            sn = normalize_surname(s)
            if not sn:
                continue
            surname_groups.setdefault(sn, set()).add(name)

    branches = {}
    for sn, members in surname_groups.items():
        candidates = []
        for m in members:
            main, dev = _extract_surnames_from_name(m)
            if normalize_surname(main) == sn or (dev and normalize_surname(dev) == sn):
                candidates.append(m)
        if not candidates:
            candidates = list(members)

        with_year = [(m, _birth_year(graph, m)) for m in candidates if _birth_year(graph, m) is not None]
        if with_year:
            root = min(with_year, key=lambda x: x[1])[0]
        else:
            roots = [m for m in candidates if not _parent_names(graph, m)]
            root = roots[0] if roots else candidates[0]

        # BFS вниз по детям, для каждого кровного узла — добавляем супругов
        branch = set()
        visited_blood = set()
        queue = [root]
        while queue:
            node = queue.pop(0)
            if node in visited_blood:
                continue
            visited_blood.add(node)
            branch.add(node)
            for sp in _spouse_names(graph, node):
                if sp in graph:
                    branch.add(sp)
            for ch in _children_names(graph, node):
                if ch in graph and ch not in visited_blood:
                    queue.append(ch)

        branches[sn] = branch

    return branches


def collect_lineage(graph, root_name):
    if root_name not in graph:
        return {root_name}
    visited = {root_name}
    queue = [root_name]
    while queue:
        node = queue.pop(0)
        for sp in _spouse_names(graph, node):
            if sp in graph:
                visited.add(sp)
        for ch in _children_names(graph, node):
            if ch in graph and ch not in visited:
                visited.add(ch)
                queue.append(ch)
    return visited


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
