# -*- coding: utf-8 -*-
"""
gedcom_utils.py — общий парсер GEDCOM для app.py и extract_data.py.
Ветки строятся по прямым предкам главной персоны (мама/папа → их родители → ...).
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

    pid_to_name = {}
    for pid in people:
        n = name_of(pid)
        if name_counts[n] > 1:
            n = f"{n} (ID {pid})"
        pid_to_name[pid] = n

    pid_to_fams, pid_to_famc = {}, {}
    for fid, fam in families.items():
        for p in fam["husb"] + fam["wife"]:
            pid_to_fams.setdefault(p, set()).add(fid)
        for c in fam["chil"]:
            pid_to_famc.setdefault(c, set()).add(fid)

    graph = {}
    people_list = []
    for pid, rec in people.items():
        name = pid_to_name[pid]
        b_date = format_date(rec["birt_date"])
        b_place = rec["birt_place"] or "неизвестно"
        d_date = format_date(rec["deat_date"]) if (rec["deat_date"] or rec["deat_place"]) else "неизвестно"
        d_place = rec["deat_place"] or "неизвестно"

        parents, spouses, children = [], [], []

        famc_ids = set(rec.get("famc", [])) | pid_to_famc.get(pid, set())
        for fid in famc_ids:
            fam = families.get(fid)
            if not fam:
                continue
            for p in fam["husb"] + fam["wife"]:
                if p != pid and p in pid_to_name:
                    parents.append(pid_to_name[p])

        fams_ids = set(rec.get("fams", [])) | pid_to_fams.get(pid, set())
        for fid in fams_ids:
            fam = families.get(fid)
            if not fam:
                continue
            for p in fam["husb"] + fam["wife"]:
                if p != pid and p in pid_to_name:
                    spouses.append(pid_to_name[p])
            for c in fam["chil"]:
                if c in pid_to_name:
                    children.append(pid_to_name[c])

        graph[name] = {
            "parents": ", ".join(dict.fromkeys(parents)) or "неизвестно",
            "children": ", ".join(dict.fromkeys(children)) or "неизвестно",
            "spouses": ", ".join(dict.fromkeys(spouses)) or "неизвестно",
            "birth_date": b_date, "birth_place": b_place,
            "death_date": d_date, "death_place": d_place,
            "sex": rec.get("sex", ""),
            "pid": pid,
        }
        people_list.append(
            f"👤 {name}. Рождение: {b_date}, Место: {b_place}. "
            f"Смерть: {d_date}, Место: {d_place}. Родители: {graph[name]['parents']}. "
            f"Супруги: {graph[name]['spouses']}. Дети: {graph[name]['children']}."
        )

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
    if not s or s.lower() == "неизвестно":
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


def surname_stem(s):
    """Основа фамилии для объединения вариантов: Годунов/Годун, Прокопов/Прокофьев и т.п."""
    sn = normalize_surname(s)
    if not sn:
        return ""
    for suf in ("ов", "ев", "ёв", "ин", "ын", "ский", "цкий"):
        if sn.endswith(suf) and len(sn) > len(suf) + 2:
            sn = sn[:-len(suf)]
            break
    # простые чередования
    sn = sn.replace("ф", "п").replace("в", "б")
    return sn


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


def _is_stub_name(name):
    low = name.lower().strip()
    return low.startswith("неизвестн") or low.startswith("без фамилии")


def _split_val(val):
    if not val or val == "неизвестно":
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


def _has_parents(graph, name):
    return bool(_split_val(graph.get(name, {}).get("parents")))


def _has_children(graph, name):
    return bool(_split_val(graph.get(name, {}).get("children")))


def _birth_year(graph, name):
    m = re.search(r"\d{4}", graph.get(name, {}).get("birth_date", "") or "")
    return int(m.group(0)) if m else None


# ==================== ПРЯМАЯ ЛИНИЯ ПРЕДКОВ ====================

def collect_direct_ancestors(graph, main_person):
    """
    Все прямые предки выбранной персоны (родители, их родители, ...).
    Не пропускает через заглушки: идёт по parents насколько возможно.
    """
    if main_person not in graph:
        return [], {}
    ancestors = []
    # для каждого предка храним ближайшего потомка по линии (от кого пришли)
    source_child = {}
    visited = set()
    queue = [main_person]
    while queue:
        node = queue.pop(0)
        for p in _split_val(graph.get(node, {}).get("parents")):
            if p in graph and p not in visited:
                visited.add(p)
                ancestors.append(p)
                source_child[p] = node
                queue.append(p)
    return ancestors, source_child


def _inherit_surname_down(graph, name, source_child):
    """
    Если у предка фамилия не известна, берём фамилию у потомка ниже по линии.
    """
    cur = name
    seen = set()
    while cur in source_child and cur not in seen:
        seen.add(cur)
        nxt = source_child[cur]
        main, dev = _extract_surnames_from_name(nxt)
        sn = normalize_surname(dev or main)
        if sn and not _is_stub_name(nxt):
            return sn
        cur = nxt
    return ""


def _resolve_root_surname(graph, root, source_child):
    main, dev = _extract_surnames_from_name(root)
    sn = normalize_surname(dev or main)
    if sn and not _is_stub_name(root):
        return sn
    # фамилия у потомка ниже
    sn_down = _inherit_surname_down(graph, root, source_child)
    if sn_down:
        return sn_down
    # фамилия у детей
    for ch in _split_val(graph.get(root, {}).get("children")):
        if ch in graph:
            cmain, cdev = _extract_surnames_from_name(ch)
            csn = normalize_surname(cdev or cmain)
            if csn and not _is_stub_name(ch):
                return csn
    return ""


def find_lineage_roots(graph, main_person):
    """
    Возвращает список корней (верхних предков по прямой линии) с их фамилиями.
    Идём вверх по каждой линии до упора; если у узла нет фамилии — берём у потомка.
    Если супруг предка имеет родителей — главнее сторона супруга (поднимаемся к нему).
    """
    ancestors, source_child = collect_direct_ancestors(graph, main_person)
    ancestor_set = set(ancestors)

    roots = []
    for a in ancestors:
        if _has_parents(graph, a):
            continue
        if not _has_children(graph, a):
            continue

        # если супруг имеет родителей — этот узел не корень, корень на стороне супруга
        spouses = _split_val(graph.get(a, {}).get("spouses"))
        if spouses:
            spouse_with_parents = [sp for sp in spouses if sp in graph and _has_parents(graph, sp)]
            if spouse_with_parents:
                continue

        sn = _resolve_root_surname(graph, a, source_child)
        if not sn:
            continue

        roots.append((a, sn))

    return roots


# ==================== ВЕТКИ ====================

def collect_descendants(graph, root):
    branch = set()
    visited = set()
    queue = [root]
    while queue:
        node = queue.pop(0)
        if node in visited:
            continue
        visited.add(node)
        branch.add(node)

        for sp in _split_val(graph.get(node, {}).get("spouses")):
            if sp in graph:
                branch.add(sp)

        for ch in _split_val(graph.get(node, {}).get("children")):
            if ch in graph and ch not in visited:
                queue.append(ch)
    return branch


def split_into_branches(graph, main_person=None, min_branch_size=1, max_branches=9999):
    """
    Ветки — от прямых предков main_person.
    Прямые ветки не отбрасываются по порогу (порог min_branch_size применяется только к объединению).
    Объединение фамилий-вариантов по основе.
    """
    if main_person is None:
        main_person = next(iter(graph.keys()))

    roots = find_lineage_roots(graph, main_person)

    branches = {}
    stem_to_branch = {}

    for root, sn in roots:
        branch = collect_descendants(graph, root)
        stem = surname_stem(sn)

        if stem in stem_to_branch:
            # объединяем в одну ветку (дубликаты людей допускаются)
            bname = stem_to_branch[stem]
            branches[bname] |= branch
        else:
            bname = sn
            stem_to_branch[stem] = bname
            branches[bname] = branch

    # применяем порог только к фамилиям, не являющимся прямыми предками
    # (прямые фамилии уже в branches и не удаляются)
    return branches


def collect_lineage(graph, root_name):
    return collect_descendants(graph, root_name)


def branch_stats(graph, branch_name, branch_set):
    all_with_surname = set()
    for n in graph:
        main, dev = _extract_surnames_from_name(n)
        if normalize_surname(main) == branch_name or (dev and normalize_surname(dev) == branch_name):
            all_with_surname.add(n)
    missing = all_with_surname - branch_set
    return {
        "size": len(branch_set),
        "with_surname_total": len(all_with_surname),
        "missing": sorted(missing),
    }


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
