# -*- coding: utf-8 -*-
# extract_data.py — создаёт my_family_knowledge.txt через gedcom_utils.
import glob
from gedcom_utils import parse_gedcom, format_date, split_name

ged_files = glob.glob("*.ged")
if not ged_files:
    raise SystemExit("GEDCOM-файл (.ged) не найден в этой папке!")
GEDCOM_FILE = ged_files[0]
print(f"Использую файл: {GEDCOM_FILE}")

OUTPUT_FILE = "my_family_knowledge.txt"


def main():
    people, families = parse_gedcom(GEDCOM_FILE)
    print(f"Прочитано людей: {len(people)}, семей: {len(families)}")

    def name_of(pid):
        rec = people.get(pid)
        if not rec or not rec["names"]:
            return "неизвестный"
        return split_name(rec["names"][0])

    blocks = []
    seen = {}
    for pid, rec in people.items():
        name = name_of(pid)
        if name in seen:
            seen[name] += 1
            name = f"{name} (ID {pid})"
        else:
            seen[name] = 1

        lines = [f"Человек: {name}."]
        if rec["sex"] == "M":
            lines.append("Пол: мужской.")
        elif rec["sex"] == "F":
            lines.append("Пол: женский.")

        lines.append(f"Рождение: {format_date(rec['birt_date'])}, место: {rec['birt_place'] or 'неизвестно'}.")
        if rec["deat_date"] or rec["deat_place"]:
            lines.append(f"Смерть: {format_date(rec['deat_date'])}, место: {rec['deat_place'] or 'неизвестно'}.")

        parent_lines = []
        for fid, fam in families.items():
            if pid in fam["chil"]:
                for p in fam["husb"]:
                    parent_lines.append("отец: " + name_of(p))
                for p in fam["wife"]:
                    parent_lines.append("мать: " + name_of(p))
        if parent_lines:
            lines.append("Родители: " + ", ".join(parent_lines) + ".")

        spouse_names, child_names = [], []
        role = "Супруг(а)"
        if rec["sex"] == "M":
            role = "Супруга"
        elif rec["sex"] == "F":
            role = "Супруг"
        for fid, fam in families.items():
            if pid in fam["husb"] or pid in fam["wife"]:
                spouse_names += [name_of(p) for p in fam["husb"] + fam["wife"] if p != pid]
                child_names += [name_of(c) for c in fam["chil"]]
        if spouse_names:
            lines.append(f"{role}: " + ", ".join(dict.fromkeys(spouse_names)) + ".")
        if child_names:
            lines.append("Дети: " + ", ".join(dict.fromkeys(child_names)) + ".")

        blocks.append("\n".join(lines))

    with open(OUTPUT_FILE, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n---\n".join(blocks) + "\n")

    print(f"Готово! Записей: {len(blocks)}")
    print("Первые 3 записи для проверки:")
    for b in blocks[:3]:
        print("-----")
        print(b)


if __name__ == "__main__":
    main()
