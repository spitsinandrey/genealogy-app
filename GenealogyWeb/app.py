import streamlit as st
import requests
import os
import re
import urllib.parse
import pandas as pd
import docx
from docx.shared import Pt
from io import BytesIO
from gedcom.parser import Parser
from gedcom.element.individual import IndividualElement
from gedcom.element.family import FamilyElement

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

# --- СЛОВАРЬ МЕСЯЦЕВ ---
MONTHS_RU = {
    'JAN': 'января', 'FEB': 'февраля', 'MAR': 'марта', 'APR': 'апреля',
    'MAY': 'мая', 'JUN': 'июня', 'JUL': 'июля', 'AUG': 'августа',
    'SEP': 'сентября', 'OCT': 'октября', 'NOV': 'ноября', 'DEC': 'декабря'
}

def translate_date(date_str):
    if not date_str or date_str.lower() == "неизвестно":
        return "неизвестно"
    cleaned = re.sub(r'@#.*?@', '', date_str).strip()
    for eng, rus in MONTHS_RU.items():
        if eng in cleaned.upper():
            cleaned = re.sub(eng, rus, cleaned, flags=re.IGNORECASE)
            break
    if re.search(r'\d{4}', cleaned) and 'г.' not in cleaned:
        cleaned += ' г.'
    return cleaned.strip()

# --- ПАРСИНГ ---
def parse_gedcom(uploaded_file):
    temp_path = f"temp_{uploaded_file.name}"
    with open(temp_path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    
    gedcom_parser = Parser()
    gedcom_parser.parse_file(temp_path)
    root_elements = gedcom_parser.get_element_list()
    
    individuals = [el for el in root_elements if isinstance(el, IndividualElement)]
    families = [el for el in root_elements if isinstance(el, FamilyElement)]
    
    id_to_name = {}
    id_to_famc = {}
    id_to_fams = {}
    
    for person in individuals:
        p_id = person.get_pointer()
        name = person.get_name()
        name_str = " ".join([str(i).replace("'", "").replace('"', '') for i in name if i]) if isinstance(name, tuple) else str(name)
        id_to_name[p_id] = name_str
        
        famc = [c.get_value() for c in person.get_child_elements() if c.get_tag() == 'FAMC']
        fams = [c.get_value() for c in person.get_child_elements() if c.get_tag() == 'FAMS']
        id_to_famc[p_id] = famc
        id_to_fams[p_id] = fams

    family_graph = {}
    people_list = []
    
    for person in individuals:
        p_id = person.get_pointer()
        name_str = id_to_name[p_id]
        
        b_date, b_place, d_date, d_place = "неизвестно", "неизвестно", "неизвестно", "неизвестно"
        
        for child in person.get_child_elements():
            if child.get_tag() == 'BIRT':
                for sub in child.get_child_elements():
                    if sub.get_tag() == 'DATE': b_date = translate_date(sub.get_value())
                    if sub.get_tag() == 'PLAC': b_place = sub.get_value()
            if child.get_tag() == 'DEAT':
                for sub in child.get_child_elements():
                    if sub.get_tag() == 'DATE': d_date = translate_date(sub.get_value())
                    if sub.get_tag() == 'PLAC': d_place = sub.get_value()

        parents_names = []
        for fam_id in id_to_famc[p_id]:
            for fam in families:
                if fam.get_pointer() == fam_id:
                    for child in fam.get_child_elements():
                        if child.get_tag() == 'HUSB' and child.get_value() in id_to_name:
                            parents_names.append(id_to_name[child.get_value()])
                        if child.get_tag() == 'WIFE' and child.get_value() in id_to_name:
                            parents_names.append(id_to_name[child.get_value()])
                            
        children_names = []
        spouses_names = []
        for fam_id in id_to_fams[p_id]:
            for fam in families:
                if fam.get_pointer() == fam_id:
                    for child in fam.get_child_elements():
                        if child.get_tag() == 'CHIL' and child.get_value() in id_to_name:
                            children_names.append(id_to_name[child.get_value()])
                        if child.get_tag() == 'HUSB' and child.get_value() in id_to_name and child.get_value() != p_id:
                            spouses_names.append(id_to_name[child.get_value()])
                        if child.get_tag() == 'WIFE' and child.get_value() in id_to_name and child.get_value() != p_id:
                            spouses_names.append(id_to_name[child.get_value()])
                            
        parents_str = ", ".join(parents_names) if parents_names else "неизвестно"
        children_str = ", ".join(children_names) if children_names else "неизвестно"
        spouses_str = ", ".join(spouses_names) if spouses_names else "неизвестно"
        
        family_graph[name_str] = {
            "parents": parents_str,
            "children": children_str,
            "spouses": spouses_str,
            "birth_date": b_date,
            "birth_place": b_place,
            "death_date": d_date,
            "death_place": d_place,
            "raw": f"👤 {name_str}. Рождение: {b_date}, Место: {b_place}. Смерть: {d_date}, Место: {d_place}. Родители: {parents_str}. Супруги: {spouses_str}. Дети: {children_str}."
        }
        people_list.append(family_graph[name_str]["raw"])
    
    os.remove(temp_path)
    return people_list, family_graph

# --- ГЕНЕРАТОР ССЫЛОК ---
def generate_archive_links(person_name, data):
    # Извлекаем данные
    full_name = person_name
    parts = full_name.split()
    
    # Пытаемся разделить на Имя и Фамилию (очень грубо, но для поиска сойдет)
    # В русских именах обычно 3 части: Имя Отчество Фамилия, или Фамилия Имя Отчество
    surname = parts[-1] if len(parts) > 1 else ""
    firstname = parts[0] if len(parts) > 0 else ""
    
    b_date = data.get("birth_date", "неизвестно")
    # Ищем год в дате (4 цифры)
    year_match = re.search(r'\d{4}', b_date)
    year = year_match.group(0) if year_match else ""
    
    place = data.get("birth_place", "неизвестно")
    if place == "неизвестно": place = ""
    
    # Кодируем для URL
    q_full = urllib.parse.quote(full_name)
    q_surname = urllib.parse.quote(surname)
    q_first = urllib.parse.quote(firstname)
    q_place = urllib.parse.quote(place)
    q_year = urllib.parse.quote(year)
    
    links = {}
    
    # 1. Яндекс Архивы (общий текстовый поиск)
    links["📜 Яндекс.Архивы"] = f"https://ya.ru/archive/search?text={q_full}+{q_year}+{q_place}"
    
    # 2. Память Народа (ВОВ)
    links["🇷🇺 Память Народа"] = f"https://pamyat-naroda.ru/heroes/?last_name={q_surname}&first_name={q_first}&date_birth={q_year}&place_birth={q_place}"
    
    # 3. gwar.mil.ru (Первая Мировая)
    links["⚔️ Первая Мировая"] = f"https://gwar.mil.ru/heroes/?last_name={q_surname}&first_name={q_first}&date_birth={q_year}"
    
    # 4. Familio (поиск по базе)
    links["🌳 Familio"] = f"https://familio.org/search?query={q_full}"
    
    # 5. Открытый список (репрессии)
    links["📖 Открытый список"] = f"https://ru.openlist.wiki/index.php?title=Служебная:Поиск&search={q_full}+{q_year}"
    
    # 6. Бессмертный барак (репрессии)
    links["🕯️ Бессмертный барак"] = f"https://bessmertnybarak.com/search/?q={q_full}+{q_year}"
    
    return links

# --- ГРАФ И ОТЧЕТЫ ---
def find_path(start_name, end_name, family_graph):
    if start_name not in family_graph or end_name not in family_graph:
        return None
    queue = [[start_name]]
    visited = set()
    while queue:
        path = queue.pop(0)
        node = path[-1]
        if node == end_name: return path
        if node not in visited:
            visited.add(node)
            connections = []
            if family_graph[node]["parents"] != "неизвестно":
                connections.extend([p.strip() for p in family_graph[node]["parents"].split(",")])
            if family_graph[node]["children"] != "неизвестно":
                connections.extend([c.strip() for c in family_graph[node]["children"].split(",")])
            for conn in connections:
                if conn in family_graph and conn not in visited:
                    new_path = list(path)
                    new_path.append(conn)
                    queue.append(new_path)
    return None

def generate_docx_report(report_type, data, path_names=None):
    doc = docx.Document()
    
    if report_type == "env":
        title = f"ОТЧЕТ ОБ ОКРУЖЕНИИ: {data['name']}"
    else:
        title = "ГЕНЕАЛОГИЧЕСКИЙ ОТЧЕТ (ПРЯМАЯ ЛИНИЯ)"
        
    doc.add_heading(title, 0)
    
    if report_type == "env":
        p = data['data']
        doc.add_heading(f"Блок-персона: {data['name']}", level=1)
        doc.add_paragraph(f"Родился: {p['birth_date']} ({p['birth_place']})")
        doc.add_paragraph(f"Умер: {p['death_date']} ({p['death_place']})")
        doc.add_heading("Семья", level=2)
        doc.add_paragraph(f"Родители: {p['parents']}")
        doc.add_paragraph(f"Супруг(а): {p['spouses']}")
        doc.add_paragraph(f"Дети: {p['children']}")
        doc.add_paragraph("Доказательная база: [Вставьте сканы документов]")
    else:
        doc.add_heading("Цепочка поколений", level=1)
        for i, name in enumerate(path_names):
            p = data[name]
            parent_in_line = path_names[i-1] if i > 0 else "Неизвестен (начало линии)"
            child_in_line = path_names[i+1] if i < len(path_names)-1 else "Неизвестен (конец линии)"
            doc.add_heading(f"Блок-персона: {name}", level=2)
            doc.add_paragraph(f"Родился: {p['birth_date']} ({p['birth_place']})")
            doc.add_paragraph(f"Умер: {p['death_date']} ({p['death_place']})")
            doc.add_paragraph(f"Родитель (по линии): {parent_in_line}")
            doc.add_paragraph(f"Ребенок (по линии): {child_in_line}")
            doc.add_paragraph(f"Супруг(а): {p['spouses']}")
            doc.add_paragraph("Доказательная база: [Вставьте сканы]")
            
    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer

# --- ВКЛАДКИ ---
tab1, tab2 = st.tabs(["Проект 1", "Проект 2"])

with tab1:
    uploaded_file_1 = st.file_uploader("Загрузите GEDCOM файл (.ged)", type=["ged"], key="upload_1")
    if uploaded_file_1 is not None:
        if "people_1" not in st.session_state:
            with st.spinner("Обрабатываю..."):
                st.session_state.people_1, st.session_state.graph_1 = parse_gedcom(uploaded_file_1)
    
    if "people_1" in st.session_state:
        st.success(f"Дерево загружено! Найдено: {len(st.session_state.people_1)}")
        
        st.markdown("### 🔗 Генератор ссылок для поиска в архивах")
        search_person = st.selectbox("Выберите персону для поиска:", list(st.session_state.graph_1.keys()), key="sel_link_1")
        
        if st.button("Сгенерировать ссылки"):
            p_data = st.session_state.graph_1[search_person]
            links = generate_archive_links(search_person, p_data)
            
            st.markdown(f"**Ссылки для поиска:** {search_person}")
            st.caption(f"Год: {p_data['birth_date']} | Место: {p_data['birth_place']}")
            
            # Выводим кнопки в 2 колонки
            cols = st.columns(2)
            for i, (name, url) in enumerate(links.items()):
                with cols[i % 2]:
                    st.link_button(name, url, use_container_width=True)
                    
        st.markdown("---")
        st.markdown("### 📊 Генератор отчетов")
        report_type = st.radio("Тип отчета:", ["Окружение", "Прямая линия"], horizontal=True)
        
        if report_type == "Окружение":
            sel_person = st.selectbox("Выберите персону:", list(st.session_state.graph_1.keys()), key="sel_env_1")
            if st.button("Сформировать"):
                docx_buffer = generate_docx_report("env", {"name": sel_person, "data": st.session_state.graph_1[sel_person]})
                st.download_button("📥 Скачать Word (.docx)", data=docx_buffer, file_name=f"env_{sel_person}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="dl_env_1")
                
                p = st.session_state.graph_1[sel_person]
                st.markdown(f"**Блок-персона: {sel_person}**")
                st.write(f"Родился: {p['birth_date']} ({p['birth_place']})")
                st.write(f"Умер: {p['death_date']} ({p['death_place']})")
                st.write(f"Родители: {p['parents']}")
                st.write(f"Супруг(а): {p['spouses']}")
                st.write(f"Дети: {p['children']}")

        else:
            all_names = list(st.session_state.graph_1.keys())
            col1, col2 = st.columns(2)
            with col1: start_p = st.selectbox("Старший:", all_names, key="s1")
            with col2: end_p = st.selectbox("Младший:", all_names, key="e1")
            
            if st.button("Построить линию"):
                path = find_path(start_p, end_p, st.session_state.graph_1)
                if path:
                    st.success(f"Найдено: {' -> '.join(path)}")
                    docx_buffer = generate_docx_report("line", st.session_state.graph_1, path)
                    st.download_button("📥 Скачать Word (.docx)", data=docx_buffer, file_name=f"line_{start_p}_{end_p}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="dl_line_1")
                    
                    for i, name in enumerate(path):
                        p = st.session_state.graph_1[name]
                        parent = path[i-1] if i > 0 else "Начало"
                        child = path[i+1] if i < len(path)-1 else "Конец"
                        st.markdown(f"**{name}**")
                        st.write(f"Род: {p['birth_date']} - {p['death_date']}")
                        st.write(f"Линия: {parent} -> {name} -> {child}")
                        st.write(f"Супруг(а): {p['spouses']}")
                else:
                    st.error("Связь не найдена.")

# --- ВТОРАЯ ВКЛАДКА (Аналогично) ---
with tab2:
    uploaded_file_2 = st.file_uploader("Загрузите GEDCOM файл (.ged)", type=["ged"], key="upload_2")
    if uploaded_file_2 is not None:
        if "people_2" not in st.session_state:
            with st.spinner("Обрабатываю..."):
                st.session_state.people_2, st.session_state.graph_2 = parse_gedcom(uploaded_file_2)
    
    if "people_2" in st.session_state:
        st.success(f"Дерево загружено! Найдено: {len(st.session_state.people_2)}")
        
        st.markdown("### 🔗 Генератор ссылок для поиска в архивах")
        search_person_2 = st.selectbox("Выберите персону для поиска:", list(st.session_state.graph_2.keys()), key="sel_link_2")
        
        if st.button("Сгенерировать ссылки", key="btn_link_2"):
            p_data_2 = st.session_state.graph_2[search_person_2]
            links_2 = generate_archive_links(search_person_2, p_data_2)
            
            st.markdown(f"**Ссылки для поиска:** {search_person_2}")
            st.caption(f"Год: {p_data_2['birth_date']} | Место: {p_data_2['birth_place']}")
            
            cols_2 = st.columns(2)
            for i, (name, url) in enumerate(links_2.items()):
                with cols_2[i % 2]:
                    st.link_button(name, url, use_container_width=True)
                    
        st.markdown("---")
        st.markdown("### 📊 Генератор отчетов")
        report_type_2 = st.radio("Тип отчета:", ["Окружение", "Прямая линия"], horizontal=True, key="radio_2")
        
        if report_type_2 == "Окружение":
            sel_person_2 = st.selectbox("Выберите персону:", list(st.session_state.graph_2.keys()), key="sel_env_2")
            if st.button("Сформировать", key="btn_env_2"):
                docx_buffer = generate_docx_report("env", {"name": sel_person_2, "data": st.session_state.graph_2[sel_person_2]})
                st.download_button("📥 Скачать Word (.docx)", data=docx_buffer, file_name=f"env_{sel_person_2}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="dl_env_2")
                
                p = st.session_state.graph_2[sel_person_2]
                st.markdown(f"**Блок-персона: {sel_person_2}**")
                st.write(f"Родился: {p['birth_date']} ({p['birth_place']})")
                st.write(f"Умер: {p['death_date']} ({p['death_place']})")
                st.write(f"Родители: {p['parents']}")
                st.write(f"Супруг(а): {p['spouses']}")
                st.write(f"Дети: {p['children']}")

        else:
            all_names_2 = list(st.session_state.graph_2.keys())
            col1, col2 = st.columns(2)
            with col1: start_p_2 = st.selectbox("Старший:", all_names_2, key="s2")
            with col2: end_p_2 = st.selectbox("Младший:", all_names_2, key="e2")
            
            if st.button("Построить линию", key="btn_line_2"):
                path_2 = find_path(start_p_2, end_p_2, st.session_state.graph_2)
                if path_2:
                    st.success(f"Найдено: {' -> '.join(path_2)}")
                    docx_buffer = generate_docx_report("line", st.session_state.graph_2, path_2)
                    st.download_button("📥 Скачать Word (.docx)", data=docx_buffer, file_name=f"line_{start_p_2}_{end_p_2}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="dl_line_2")
                    
                    for i, name in enumerate(path_2):
                        p = st.session_state.graph_2[name]
                        parent = path_2[i-1] if i > 0 else "Начало"
                        child = path_2[i+1] if i < len(path_2)-1 else "Конец"
                        st.markdown(f"**{name}**")
                        st.write(f"Род: {p['birth_date']} - {p['death_date']}")
                        st.write(f"Линия: {parent} -> {name} -> {child}")
                        st.write(f"Супруг(а): {p['spouses']}")
                else:
                    st.error("Связь не найдена.")
