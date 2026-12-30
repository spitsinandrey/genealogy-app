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
    build_branch_context, collect_lineage, find_lineage_roots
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


# --- ОТЧЕТЫ ---
def find_path(start_name, end_name, family_graph):
    if start_name not in family_graph or end_name not in family_graph:
        return None
    queue = [[start_name]]
    visited = {start_name}
    while queue:
        path = queue.pop(0)
        node = path[-1]
        if node == end_name:
            return path
        connections = []
        for key in ("parents", "children", "spouses"):
            val = family_graph[node].get(key, "неизвестно")
            if val and val != "неизвестно":
                connections.extend([x.strip() for x in val.split(",")])
        for conn in connections:
            if conn in family_graph and conn not in visited:
                visited.add(conn)
                queue.append(path + [conn])
    return None


def generate_docx_report(report_type, data, path_names=None):
    doc = docx.Document()
    title = f"ОТЧЕТ ОБ ОКРУЖЕНИИ: {data['name']}" if report_type == "env" else "ГЕНЕАЛОГИЧЕСКИЙ ОТЧЕТ (ПРЯМАЯ ЛИНИЯ)"
    doc.add_heading(title, 0)

    if report_type == "env":
        p = data["data"]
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
            parent_in_line = path_names[i - 1] if i > 0 else "Неизвестен (начало линии)"
            child_in_line = path_names[i + 1] if i < len(path_names) - 1 else "Неизвестен (конец линии)"
            doc.add_heading(f"Блок-персона: {name}", level=2)
            doc.add_paragraph(f"Родился: {p['birth_date']} ({p['birth_place']})")
            doc.add_paragraph(f"Умер: {p['death_date']} ({p['death_place']})")
            doc.add_paragraph(f"Связь по линии: {parent_in_line} <-> {name} <-> {child_in_line}")
            doc.add_paragraph(f"Супруг(а): {p['spouses']}")
            doc.add_paragraph("Доказательная база: [Вставьте сканы]")
    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer


# --- ЭКСПОРТ ДЛЯ НЕЙРОСЕТИ (один файл) ---
def build_ai_context(graph, people_list, source_name="GEDCOM"):
    all_names = set(graph.keys())
    return build_branch_context(graph, all_names, "ВСЯ БАЗА", source_name)


def make_docx_from_text(text, title="Генеалогическая база для нейросети"):
    doc = docx.Document()
    doc.add_heading(title, 0)
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if line.startswith("### "):
            doc.add_heading(line[4:], level=2)
        elif line.startswith("## "):
            doc.add_heading(line[3:], level=1)
        elif line.startswith("# "):
            doc.add_heading(line[2:], level=0)
        elif line.startswith("- "):
            doc.add_paragraph(line[2:], style="List Bullet")
        else:
            doc.add_paragraph(line)
    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


def safe_filename(name):
    return re.sub(r'[^\w\-]+', '_', name, flags=re.UNICODE).strip('_')[:80]


# --- OCR ---
def recognize_text(image_bytes):
    api_key = st.secrets["YANDEX_API_KEY"]
    folder_id = st.secrets["YANDEX_FOLDER_ID"]
    encoded_image = base64.b64encode(image_bytes).decode('utf-8')
    url = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
    headers = {"Authorization": f"Api-Key {api_key}", "Content-Type": "application/json"}
    prompt = "Распознай весь рукописный и печатный текст на этом изображении. Выведи только текст, без лишних комментариев."
    payload = {
        "modelUri": f"gpt://{folder_id}/yandexgpt-vision/latest",
        "completionOptions": {"stream": False, "temperature": 0.1, "maxTokens": 2000},
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded_image}"}}
        ]}]
    }
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=120)
        response.raise_for_status()
        return response.json()['result']['alternatives'][0]['message']['text']
    except Exception as e:
        return f"Ошибка распознавания: {e}"


# --- УНИВЕРСАЛЬНАЯ ВКЛАДКА ---
def render_project_tab(tab_key, uploaded_file):
    if uploaded_file is not None:
        if st.session_state.get(f"file_{tab_key}") != uploaded_file.name:
            with st.spinner("Обрабатываю..."):
                people, graph, raw_people, raw_fams = parse_gedcom(uploaded_file)
                st.session_state[f"people_{tab_key}"] = people
                st.session_state[f"graph_{tab_key}"] = graph
                st.session_state[f"raw_people_{tab_key}"] = raw_people
                st.session_state[f"raw_fams_{tab_key}"] = raw_fams
                st.session_state[f"file_{tab_key}"] = uploaded_file.name
                st.session_state.pop(f"branches_{tab_key}", None)
                st.session_state.pop(f"main_person_{tab_key}", None)
                st.session_state.pop(f"branch_roots_{tab_key}", None)

    if f"graph_{tab_key}" not in st.session_state:
        return

    graph = st.session_state[f"graph_{tab_key}"]
    people = st.session_state[f"people_{tab_key}"]
    raw_people = st.session_state.get(f"raw_people_{tab_key}")
    raw_fams = st.session_state.get(f"raw_fams_{tab_key}")
    st.success(f"Дерево загружено! Найдено: {len(people)}")

    warnings = validate_graph(graph, raw_people, raw_fams)
    if warnings:
        with st.expander(f"⚠️ Найдено аномалий: {len(warnings)}"):
            for w in warnings[:50]:
                st.write(w)

    # 1. Ссылки
    st.markdown("### 🔗 Генератор ссылок для поиска в архивах")
    search_person = st.selectbox("Выберите персону:", list(graph.keys()), key=f"sel_link_{tab_key}")
    if st.button("Сгенерировать ссылки", key=f"btn_link_{tab_key}"):
        p_data = graph[search_person]
        links = generate_archive_links(search_person, p_data)
        st.markdown(f"**Ссылки для поиска:** {search_person}")
        st.caption(f"Год: {p_data['birth_date']} | Место: {p_data['birth_place']}")
        cols = st.columns(2)
        for i, (name, url) in enumerate(links.items()):
            with cols[i % 2]:
                st.link_button(name, url, use_container_width=True)

    # 2. OCR
    st.markdown("---")
    st.markdown("### 📷 Распознавание текста (OCR)")
    uploaded_image = st.file_uploader("Загрузите скан/фото документа", type=["jpg", "jpeg", "png"], key=f"ocr_{tab_key}")
    if uploaded_image is not None and st.button("Распознать текст", key=f"btn_ocr_{tab_key}"):
        with st.spinner("Отправляю в Yandex Vision..."):
            text = recognize_text(uploaded_image.getvalue())
            st.text_area("Распознанный текст:", value=text, height=300)

    # 3. Отчеты
    st.markdown("---")
    st.markdown("### 📊 Генератор отчетов")
    report_type = st.radio("Тип отчета:", ["Окружение", "Прямая линия"], horizontal=True, key=f"radio_{tab_key}")
    if report_type == "Окружение":
        sel_person = st.selectbox("Выберите персону:", list(graph.keys()), key=f"sel_env_{tab_key}")
        if st.button("Сформировать", key=f"btn_env_{tab_key}"):
            docx_buffer = generate_docx_report("env", {"name": sel_person, "data": graph[sel_person]})
            st.download_button("📥 Скачать Word (.docx)", data=docx_buffer,
                               file_name=f"env_{safe_filename(sel_person)}.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            p = graph[sel_person]
            st.markdown(f"**Блок-персона: {sel_person}**")
            st.write(f"Родился: {p['birth_date']} ({p['birth_place']})")
            st.write(f"Умер: {p['death_date']} ({p['death_place']})")
            st.write(f"Родители: {p['parents']}")
            st.write(f"Супруг(а): {p['spouses']}")
            st.write(f"Дети: {p['children']}")
    else:
        all_names = list(graph.keys())
        col1, col2 = st.columns(2)
        with col1: start_p = st.selectbox("Старший:", all_names, key=f"s_{tab_key}")
        with col2: end_p = st.selectbox("Младший:", all_names, key=f"e_{tab_key}")
        if st.button("Построить линию", key=f"btn_line_{tab_key}"):
            path = find_path(start_p, end_p, graph)
            if path:
                st.success(f"Найдено: {' -> '.join(path)}")
                docx_buffer = generate_docx_report("line", graph, path)
                st.download_button("📥 Скачать Word (.docx)", data=docx_buffer,
                                   file_name=f"line_{safe_filename(start_p)}_{safe_filename(end_p)}.docx",
                                   mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                for i, name in enumerate(path):
                    p = graph[name]
                    parent = path[i - 1] if i > 0 else "Начало"
                    child = path[i + 1] if i < len(path) - 1 else "Конец"
                    st.markdown(f"**{name}**")
                    st.write(f"Род: {p['birth_date']} - {p['death_date']}")
                    st.write(f"Линия: {parent} -> {name} -> {child}")
                    st.write(f"Супруг(а): {p['spouses']}")
            else:
                st.error("Связь не найдена.")

    # 4. Экспорт для нейросети — ОДИН файл
    st.markdown("---")
    st.markdown("### 🧠 Экспорт всей базы для нейросети (один файл)")
    st.caption("Файл содержит все карточки, связи и готовую инструкцию для LLM.")
    if st.button("Собрать экспорт для ИИ (один файл)", key=f"btn_ai_{tab_key}"):
        ai_text = build_ai_context(graph, people,
                                   source_name=st.session_state.get(f"file_{tab_key}", "GEDCOM"))
        st.download_button("📥 Скачать .txt (DeepSeek/Google)",
                           data=ai_text.encode("utf-8"),
                           file_name="genealogy_for_ai.txt",
                           mime="text/plain",
                           key=f"dl_ai_txt_{tab_key}")
        docx_buf = make_docx_from_text(ai_text)
        st.download_button("📥 Скачать .docx (ChatGPT/Word)",
                           data=docx_buf,
                           file_name="genealogy_for_ai.docx",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                           key=f"dl_ai_docx_{tab_key}")

    # 5. Экспорт по веткам
    st.markdown("---")
    st.markdown("### 🌿 Экспорт по веткам (по прямым предкам главной персоны)")
    st.caption("Выберите главную персону — ветки строятся только от её прямых предков "
               "(мама/папа → их родители → … до самого дальнего).")

    main_person = st.selectbox(
        "👤 Главная персона (корень дерева):",
        list(graph.keys()),
        key=f"main_person_sel_{tab_key}"
    )

    if st.button("Разбить на ветки", key=f"btn_branches_{tab_key}"):
        with st.spinner("Строю ветки по прямым предкам..."):
            branches = split_into_branches(graph, main_person=main_person)
            # Сохраняем корни для каждой фамилии, чтобы передать в build_branch_context
            lineage = find_lineage_roots(graph, main_person)
            branch_roots = {}
            for root, sn in lineage:
                if sn in branches:
                    # берём корень, соответствующий этой фамилии
                    if sn not in branch_roots:
                        branch_roots[sn] = root
            st.session_state[f"branches_{tab_key}"] = branches
            st.session_state[f"branch_roots_{tab_key}"] = branch_roots
            st.session_state[f"main_person_{tab_key}"] = main_person
            st.success(f"Получено веток: {len(branches)}")

    branches = st.session_state.get(f"branches_{tab_key}")
    branch_roots = st.session_state.get(f"branch_roots_{tab_key}", {})

    if branches:
        st.markdown("**Список веток:**")
        for bname, comp in sorted(branches.items(), key=lambda x: -len(x[1])):
            st.write(f"- **{bname}** — {len(comp)} чел.")

        if st.button("📦 Собрать ZIP (все ветки .txt)", key=f"btn_zip_{tab_key}"):
            zip_buf = BytesIO()
            with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for bname, comp in branches.items():
                    root = branch_roots.get(bname)
                    text = build_branch_context(
                        graph, comp, bname,
                        source_name=st.session_state.get(f"file_{tab_key}", "GEDCOM"),
                        root=root
                    )
                    zf.writestr(f"{safe_filename(bname)}.txt", text.encode("utf-8"))
            zip_buf.seek(0)
            st.download_button(
                "📥 Скачать ZIP (все ветки)",
                data=zip_buf,
                file_name="genealogy_branches_txt.zip",
                mime="application/zip",
                key=f"dl_zip_{tab_key}"
            )

        st.markdown("**Скачать одну ветку:**")
        sel_branch = st.selectbox("Выберите ветку:", list(branches.keys()), key=f"sel_branch_{tab_key}")
        if st.button("Собрать файл ветки", key=f"btn_branch_one_{tab_key}"):
            root = branch_roots.get(sel_branch)
            text = build_branch_context(
                graph, branches[sel_branch], sel_branch,
                source_name=st.session_state.get(f"file_{tab_key}", "GEDCOM"),
                root=root
            )
            st.download_button(
                "📥 Скачать .txt этой ветки",
                data=text.encode("utf-8"),
                file_name=f"branch_{safe_filename(sel_branch)}.txt",
                mime="text/plain",
                key=f"dl_branch_txt_{tab_key}"
            )
            docx_buf = make_docx_from_text(text, title=f"Ветка: {sel_branch}")
            st.download_button(
                "📥 Скачать .docx этой ветки",
                data=docx_buf,
                file_name=f"branch_{safe_filename(sel_branch)}.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key=f"dl_branch_docx_{tab_key}"
            )
            st.text_area("Предпросмотр (первые 4000 символов):",
                         value=text[:4000], height=300, key=f"preview_branch_{tab_key}")


# --- ВКЛАДКИ ---
tab1, tab2 = st.tabs(["Проект 1", "Проект 2"])
with tab1:
    uploaded_1 = st.file_uploader("Загрузите GEDCOM файл (.ged)", type=["ged"], key="upload_1")
    render_project_tab("1", uploaded_1)
with tab2:
    uploaded_2 = st.file_uploader("Загрузите GEDCOM файл (.ged)", type=["ged"], key="upload_2")
    render_project_tab("2", uploaded_2)
