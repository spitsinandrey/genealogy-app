# -*- coding: utf-8 -*-
"""
gedcom_utils.py — парсер GEDCOM и разбиение на ветки по прямым предкам.
Ветка = первый предок фамилии + его КРОВНЫЕ потомки + супруги этих потомков.
Плюс: коды d'Aboville, проверка односторонних связей FAMC/CHIL,
поля OCCU/EDUC/RELI.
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

COMMON_NAMES = {
    "федор", "фёдор", "ефим", "трофим", "николай", "никита", "никит", "абрам",
    "арсентий", "арсений", "иван", "петр", "пётр", "алексей", "александр",
    "андрей", "борис", "василий", "виктор", "владимир", "григорий", "дмитрий",
    "евгений", "захар", "игнатий", "илья", "иосиф", "карп", "кирилл", "константин",
    "лаврентий", "максим", "марк", "михаил", "никифор", "павел", "роман",
    "семен", "семён", "сергей", "степан", "тимофей", "фома", "яков",
    "анна", "анастасия", "валентина", "вера", "галина", "дарья", "екатерина",
    "елена", "елизавета", "зоя", "ирина", "клавдия", "ксения", "лидия",
    "любовь", "людмила", "маргарита", "мария", "матрена", "матрёна", "надежда",
    "наталья", "нина", "ольга", "пелагея", "прасковья", "раиса", "светлана",
    "софия", "софья", "татьяна", "ульяна", "фаина", "христина", "юлия",
    "неизвестно", "неизвестный", "неизвестная", "без", "фамилии",
}

FAMILY_SUFFIXES = (
    "ов", "ев", "ёв", "ин", "ын", "ский", "цкий", "ая", "ой", "ко", "ук", "юк",
    "ич", "ян", "дзе", "швили", "чук", "енко", "инко", "ых", "их",
)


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
                                                  "famc": [], "fams": [], "occu": "", "educ": "",
                                                  "reli": ""})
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
            ctx = tag if tag in ("NAME", "BIRT", "DEAT", "SEX", "HUSB", "WIFE", "CHIL",
                                 "FAMC", "FAMS", "OCCU", "EDUC", "RELI") else None
            if cur_type == "INDI" and tag == "NAME" and value:
                cur["names"].append(value)
            elif cur_type == "INDI" and tag == "SEX":
                cur["sex"] = value
            elif cur_type == "INDI" and tag == "FAMC":
                cur["famc"].append(value)
            elif cur_type == "INDI" and tag == "FAMS":
                cur["fams"].append(value)
            elif cur_type == "INDI" and tag == "OCCU":
                cur["occu"] = value
            elif cur_type == "INDI" and tag == "EDUC":
                cur["educ"] = value
            elif cur_type == "INDI" and tag == "RELI":
                cur["reli"] = value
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
            "occu": rec.get("occu", ""),
            "educ": rec.get("educ", ""),
            "reli": rec.get("reli", ""),
            "pid": pid,
        }
        people_list.append(
            f"👤 {name}. Рождение: {b_date}, Место: {b_place}. "
            f"Смерть: {d_date}, Место: {d_place}. Родители: {graph[name]['parents']}. "
            f"Супруги: {graph[name]['spouses']}. Дети: {graph[name]['children']}."
        )

    return people_list, graph


def validate_graph(graph, people=None, families=None):
    """
    Аномалии дат + односторонние связи FAMC/CHIL (если переданы people/families).
    """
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

    # Проверка односторонних связей FAMC/CHIL, если переданы people/families
    if people and families:
        def name_of(pid):
            rec = people.get(pid)
            if not rec or not rec["names"]:
                return "неизвестный"
            return split_name(rec["names"][0])

        # FAMC у ребёнка, но CHIL в семье отсутствует
        for pid, rec in people.items():
            for fid in rec.get("famc", []):
                fam = families.get(fid)
                if fam and pid not in fam["chil"]:
                    warnings.append(
                        f"⚠️ FAMC/CHIL: у {name_of(pid)} указана семья {fid}, "
                        f"но в семье нет CHIL для него"
                    )
        # CHIL в семье, но FAMC у ребёнка отсутствует
        for fid, fam in families.items():
            for cid in fam["chil"]:
                rec = people.get(cid)
                if rec is not None and fid not in rec.get("famc", []):
                    warnings.append(
                        f"⚠️ FAMC/CHIL: {name_of(cid)} числится CHIL в семье {fid}, "
                        f"но у него нет FAMC {fid}"
                    )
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
    sn = normalize_surname(s)
    if not sn:
        return ""
    for suf in ("ов", "ев", "ёв", "ин", "ын", "ский", "цкий"):
        if sn.endswith(suf) and len(sn) > len(suf) + 2:
            sn = sn[:-len(suf)]
            break
    sn = sn.replace("цын", "цин")
    return sn


def _extract_surnames_from_name(name):
    devichya = None
    m = re.search(r"\(([^()]+)\)", name)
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


def _looks_like_surname(token):
    if not token:
        return False
    low = token.lower().strip("(),.")
    if low in COMMON_NAMES:
        return False
    if low.startswith("неизвестн") or low.startswith("без"):
        return False
    if len(low) < 3:
        return False
    for suf in FAMILY_SUFFIXES:
        if low.endswith(suf) and len(low) > len(suf) + 1:
            return True
    return False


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
    if main_person not in graph:
        return [], {}
    ancestors = []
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


def _surname_candidate(graph, name, source_child):
    main, dev = _extract_surnames_from_name(name)
    for s in (dev, main):
        if s and _looks_like_surname(s):
            return normalize_surname(s)

    cur = name
    seen = set()
    while cur in source_child and cur not in seen:
        seen.add(cur)
        nxt = source_child[cur]
        nmain, ndev = _extract_surnames_from_name(nxt)
        for s in (ndev, nmain):
            if s and _looks_like_surname(s):
                return normalize_surname(s)
        cur = nxt

    for ch in _split_val(graph.get(name, {}).get("children")):
        if ch in graph:
            cmain, cdev = _extract_surnames_from_name(ch)
            for s in (cdev, cmain):
                if s and _looks_like_surname(s):
                    return normalize_surname(s)
    return ""


def _top_of_line(graph, start):
    cur = start
    visited = set()
    while True:
        if cur in visited:
            break
        visited.add(cur)
        parents = _split_val(graph.get(cur, {}).get("parents"))
        if not parents:
            break
        cur = parents[0]
    return cur


def find_lineage_roots(graph, main_person):
    ancestors, source_child = collect_direct_ancestors(graph, main_person)
    roots = {}
    for a in ancestors:
        top = _top_of_line(graph, a)
        sn = _surname_candidate(graph, top, source_child)
        if not sn:
            sn = _surname_candidate(graph, a, source_child)
        if sn:
            roots.setdefault(top, sn)
    return list(roots.items())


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

        spouses = _split_val(graph.get(node, {}).get("spouses"))
        for sp in spouses:
            if sp in graph:
                branch.add(sp)

        allowed_parents = {node} | set(spouses)

        for ch in _split_val(graph.get(node, {}).get("children")):
            if ch not in graph or ch in visited:
                continue
            ch_parents = set(_split_val(graph[ch].get("parents")))
            if not ch_parents or (ch_parents & allowed_parents):
                queue.append(ch)
    return branch


def assign_daboville(graph, root):
    """
    Присваивает коды d'Aboville для ветки от root.
    root = '1'; дети = '1.1', '1.2'...; внуки = '1.1.1'...
    Повторные браки: если у узла несколько FAM, дети маркируются буквой (a, b, ...).
    Возвращает dict name -> code.
    """
    codes = {}
    # определим порядок браков для узла по порядку супругов
    def child_family_index(parent, child):
        spouses = _split_val(graph.get(parent, {}).get("spouses"))
        ch_parents = set(_split_val(graph.get(child, {}).get("parents")))
        for idx, sp in enumerate(spouses):
            if sp in ch_parents:
                return idx
        return 0

    codes[root] = "1"
    queue = [(root, "1")]
    while queue:
        node, code = queue.pop(0)
        children = _split_val(graph.get(node, {}).get("children"))
        if not children:
            continue
        # группируем по "семье" (по индексу супруга)
        groups = {}
        for ch in children:
            if ch not in graph:
                continue
            idx = child_family_index(node, ch)
            groups.setdefault(idx, []).append(ch)
        multi = len(groups) > 1
        for idx, chs in groups.items():
            letter = chr(ord("a") + idx) if multi else ""
            for n, ch in enumerate(chs, start=1):
                ch_code = f"{code}{letter}.{n}"
                if ch not in codes:
                    codes[ch] = ch_code
                    queue.append((ch, ch_code))
    return codes


def split_into_branches(graph, main_person=None, min_branch_size=1, max_branches=9999):
    if main_person is None:
        main_person = next(iter(graph.keys()))

    lineage = find_lineage_roots(graph, main_person)

    branches = {}
    stem_to_branch = {}

    for root, sn in lineage:
        branch = collect_descendants(graph, root)
        stem = surname_stem(sn)

        if stem in stem_to_branch:
            branches[stem_to_branch[stem]] |= branch
        else:
            stem_to_branch[stem] = sn
            branches[sn] = branch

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


def build_branch_context(graph, branch_names, branch_title, source_name="GEDCOM", root=None):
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

    codes = {}
    if root and root in graph:
        codes = assign_daboville(graph, root)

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
        "(родители / супруг / дети). Если имя встречается несколько раз — уточняй по году рождения. "
        "Коды d'Aboville показывают место персоны в дереве: 1 — родоначальник, 1.2.1 — его внук и т.д."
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
        code = codes.get(name)
        header = f"### {name}"
        if code:
            header += f" [код {code}]"
        lines.append(header)
        lines.append(f"- Рождение: {d.get('birth_date', 'неизвестно')}")
        lines.append(f"- Место рождения: {d.get('birth_place', 'неизвестно')}")
        lines.append(f"- Смерть: {d.get('death_date', 'неизвестно')}")
        lines.append(f"- Место смерти: {d.get('death_place', 'неизвестно')}")
        lines.append(f"- Родители: {d.get('parents', 'неизвестно')}")
        lines.append(f"- Супруг(а): {d.get('spouses', 'неизвестно')}")
        lines.append(f"- Дети: {d.get('children', 'неизвестно')}")
        if d.get("occu"):
            lines.append(f"- Профессия: {d['occu']}")
        if d.get("educ"):
            lines.append(f"- Образование: {d['educ']}")
        if d.get("reli"):
            lines.append(f"- Вероисповедание: {d['reli']}")
        lines.append("")

    lines.append("## СВЯЗИ (граф родства внутри ветки)")
    for name in sorted(branch_names):
        d = graph[name]
        code = codes.get(name)
        prefix = f"[{code}] " if code else ""
        lines.append(
            f"- {prefix}{name} -> родители: {d.get('parents','—')}; "
            f"супруги: {d.get('spouses','—')}; дети: {d.get('children','—')}"
        )
    lines.append("")
    return "\r\n".join(lines)
