import streamlit as st
import requests
import os
import re
import urllib.parse
import docx
from io import BytesIO
from gedcom.parser import Parser
from gedcom.element.individual import IndividualElement
from gedcom.element.family import FamilyElement
import base64
import tempfile
import zipfile

from gedcom_utils import (
    build_graph, validate_graph, split_into_branches,
    build_branch_context, collect_lineage, find_lineage_roots,
    surname_stem
)

# --- ДИЗАЙН ---
st.set_page_config(page_title="Генеалогический помощник", page_icon="🌳", layout="wide")
st.markdown("""
    <style>
    .stApp { background-color: #fcfcfc; }
    h1, h2, h3 { color: #5a6e7f; }
    .stButton>button { background-color: #e6f0fa; color: #4a5d6e; border-radius: 8px; border: 1px solid #c2d6e6; }
    .stButton>button:hover { background-color: #d0e3f5; }
    </style>
    """, unsafe_allow_html=True)

st.title("🌳 Генеалогический ассистент")


# --- ПАРСИНГ ---
def parse_gedcom(uploaded_file):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".ged") as tmp:
        tmp.write(uploaded_file.getbuffer())
        temp_path = tmp.name
    try:
        gedcom_parser = Parser()
        gedcom_parser.parse_file(temp_path)
        root_elements = gedcom_parser.get_element_list()

        individuals = [el for el in root_elements if isinstance(el, IndividualElement)]
        families = [el for el in root_elements if isinstance(el, FamilyElement)]

        people = {}
        fams = {}
        for person in individuals:
            pid = person.get_pointer()
            name = person.get_name()
            name_str = " ".join([str(i) for i in name if i]) if isinstance(name, tuple) else str(name)
            rec = {"names": [name_str], "birt_date": "", "birt_place": "",
                   "deat_date": "", "deat_place": "", "sex": "",
                   "famc": [], "fams": [], "occu": "", "educ": "", "reli": ""}
            for child in person.get_child_elements():
                if child.get_tag() == "BIRT":
                    for sub in child.get_child_elements():
                        if sub.get_tag() == "DATE": rec["birt_date"] = sub.get_value()
                        if sub.get_tag() == "PLAC": rec["birt_place"] = sub.get_value()
                if child.get_tag() == "DEAT":
                    for sub in child.get_child_elements():
                        if sub.get_tag() == "DATE": rec["deat_date"] = sub.get_value()
                        if sub.get_tag() == "PLAC": rec["deat_place"] = sub.get_value()
                if child.get_tag() == "SEX":
                    rec["sex"] = child.get_value()
                if child.get_tag() == "FAMC":
                    rec["famc"].append(child.get_value())
                if child.get_tag() == "FAMS":
                    rec["fams"].append(child.get_value())
                if child.get_tag() == "OCCU":
                    rec["occu"] = child.get_value()
                if child.get_tag() == "EDUC":
                    rec["educ"] = child.get_value()
                if child.get_tag() == "RELI":
                    rec["reli"] = child.get_value()
            people[pid] = rec

        for fam in families:
            fid = fam.get_pointer()
            rec = {"husb": [], "wife": [], "chil": []}
            for child in fam.get_child_elements():
                if child.get_tag() == "HUSB": rec["husb"].append(child.get_value())
                if child.get_tag() == "WIFE": rec["wife"].append(child.get_value())
                if child.get_tag() == "CHIL": rec["chil"].append(child.get_value())
            fams[fid] = rec

        people_list, graph = build_graph(people, fams)
        return people_list, graph, people, fams
    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass


# --- ССЫЛКИ ---
def generate_archive_links(person_name, data):
    clean_name = re.sub(r'\(.*?\)', '', person_name).strip()
    parts = clean_name.split()
    surname = parts[-1] if len(parts) > 1 else ""
    firstname = parts[0] if len(parts) > 0 else ""
    b_date = data.get("birth_date", "неизвестно")
    year_match = re.search(r'\d{4}', b_date)
    year = year_match.group(0) if year_match else ""
    place = data.get("birth_place", "неизвестно")
    if place == "неизвестно": place = ""

    q_full = urllib.parse.quote(clean_name)
    q_surname = urllib.parse.quote(surname)
    q_first = urllib.parse.quote(firstname)
    q_place = urllib.parse.quote(place)
    q_year = urllib.parse.quote(year)

    return {
        "Яндекс.Архивы": f"https://ya.ru/archive/search?text={q_full}+{q_year}+{q_place}",
        "Память Народа": f"https://pamyat-naroda.ru/heroes/?last_name={q_surname}&first_name={q_first}&date_birth={q_year}&place_birth={q_place}",
        "Первая Мировая": f"https://gwar.mil.ru/heroes/?last_name={q_surname}&first_name={q_first}&date_birth={q_year}",
        "Familio": f"https://familio.org/search?query={q_full}",
        "Открытый список": f"https://ru.openlist.wiki/index.php?title=Служебная:Поиск&search={q_full}+{q_year}",
        "Бессмертный барак": f"https://bessmertnybarak.com/search/?q={q_full}+{q_year}",
    }


# --- ОТЧЕТ
