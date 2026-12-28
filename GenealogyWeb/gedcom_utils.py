# -*- coding: utf-8 -*-
"""
gedcom_utils.py — общий парсер GEDCOM для app.py и extract_data.py.
Чистит имена, переводит даты (включая ABT/BEF/AFT и MON YYYY),
находит дубликаты имён и аномалии дат.
"""
import re

MONTHS = {
    "JAN": "января", "FEB": "февраля", "MAR": "марта", "APR": "апреля",
    "MAY": "мая", "JUN": "июня", "JUL": "июля", "AUG": "августа",
    "SEP": "сентября", "OCT": "октября", "NOV": "ноября", "DEC": "декабря",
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
    # DD MON YYYY
    if len(parts) == 3 and parts[1].upper() in MONTHS:
        return f"{prefix}{int(parts[0])} {MONTHS[parts[1].upper()]} {parts[2]} г."
    # MON YYYY
    if len(parts) == 2 and parts[0].upper() in MONTHS:
        return f"{prefix}{MONTHS[parts[0].upper()]} {parts[1]} г."
    # YYYY
    if len(parts) == 1 and parts[0].isdigit():
        return f"{prefix}{parts[0]} г." if not prefix else f"{prefix}{parts[0]} г."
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
    # чистка вложенных скобок и слэшей
    s = re.sub(r"\(+", "(", s)
    s = re.sub(r"\)+", ")", s)
    s = s.replace("/", "").strip()
    # заглушки
    if re.fullmatch(r"[\.\?\s]+", s) or s in ("", "?"):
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
    """Возвращает graph: name -> dict, как ожидает app.py, и список people_list."""
    def name_of(pid):
        rec = people.get(pid)
        if not rec or not rec["names"]:
            return "неизвестный"
        return split_name(rec["names"][0])

    graph = {}
    people_list = []
    name_counts = {}
    for pid in people:
        n = name_of(pid)
        name_counts[n] = name_counts.get(n, 0) + 1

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
            "raw": f"👤 {name}. Рождение: {b_date}, Место: {b_place}. "
                   f"Смерть: {d_date}, Место: {d_place}. Родители: {parents_str}. "
                   f"Супруги: {spouses_str}. Дети: {children_str}."
        }
        people_list.append(graph[name]["raw"])

    return people_list, graph


def validate_graph(graph):
    """Ищет аномалии: ребёнок родился раньше родителя / разница < 12 лет."""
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
