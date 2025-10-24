import sqlite3
from datetime import datetime, timedelta
import pandas as pd
import streamlit as st

DB_PATH = "data.db"

def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS companies(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        siret TEXT,
        email TEXT,
        phone TEXT
    );""")
    cur.execute("""CREATE TABLE IF NOT EXISTS sessions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        kind TEXT CHECK(kind IN ('SST initiale','SST recyclage')) NOT NULL,
        date_start TEXT NOT NULL,
        date_end TEXT NOT NULL,
        capacity INTEGER NOT NULL,
        location TEXT,
        notes TEXT
    );""")
    cur.execute("""CREATE TABLE IF NOT EXISTS trainees(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_id INTEGER NOT NULL,
        last_name TEXT NOT NULL,
        first_name TEXT NOT NULL,
        email TEXT,
        phone TEXT,
        last_cert_date TEXT,  -- date obtention/renouvellement précédent si connu
        FOREIGN KEY(company_id) REFERENCES companies(id)
    );""")
    cur.execute("""CREATE TABLE IF NOT EXISTS enrollments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trainee_id INTEGER NOT NULL,
        session_id INTEGER NOT NULL,
        status TEXT CHECK(status IN ('confirmé','attente','annulé')) NOT NULL DEFAULT 'confirmé',
        created_at TEXT NOT NULL,
        UNIQUE(trainee_id, session_id),
        FOREIGN KEY(trainee_id) REFERENCES trainees(id),
        FOREIGN KEY(session_id) REFERENCES sessions(id)
    );""")
    con.commit()
    con.close()

def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def session_free_slots(con, session_id):
    cap = pd.read_sql_query("SELECT capacity FROM sessions WHERE id=?", con, params=[session_id]).iloc[0,0]
    used = pd.read_sql_query("SELECT COUNT(*) c FROM enrollments WHERE session_id=? AND status='confirmé'", con, params=[session_id]).iloc[0,0]
    return cap - used

def next_mac_date(last_cert_date, months=24):
    if not last_cert_date:
        return ""
    try:
        d = datetime.fromisoformat(last_cert_date[:10])
        m = d.month + months
        y = d.year + (m-1)//12
        m = ((m-1)%12)+1
        day = min(d.day, 28)  # simple safe clamp
        return datetime(y, m, day).date().isoformat()
    except Exception:
        return ""

st.set_page_config(page_title="Gestion SST", layout="wide")
init_db()
con = get_conn()

st.title("Gestion des formations SST")

tabs = st.tabs(["Entreprises", "Sessions", "Salariés", "Inscriptions", "Tableaux & Export"])

# --- ENTREPRISES ---
with tabs[0]:
    st.subheader("Ajouter une entreprise")
    with st.form("add_company"):
        c_name = st.text_input("Nom de l'entreprise*", "")
        c_siret = st.text_input("SIRET", "")
        c_email = st.text_input("Email", "")
        c_phone = st.text_input("Téléphone", "")
        ok = st.form_submit_button("Enregistrer")
        if ok and c_name.strip():
            try:
                con.execute("INSERT INTO companies(name, siret, email, phone) VALUES(?,?,?,?)",
                            (c_name.strip(), c_siret.strip(), c_email.strip(), c_phone.strip()))
                con.commit()
                st.success("Entreprise enregistrée.")
            except sqlite3.IntegrityError:
                st.error("Cette entreprise existe déjà.")
    st.divider()
    dfc = pd.read_sql_query("SELECT id, name, siret, email, phone FROM companies ORDER BY name", con)
    st.dataframe(dfc, use_container_width=True)

# --- SESSIONS ---
with tabs[1]:
    st.subheader("Créer une session")
    with st.form("add_session"):
        s_title = st.text_input("Intitulé*", "SST Initiale - Session")
        s_kind = st.selectbox("Type*", ["SST initiale","SST recyclage"])
        col1,col2 = st.columns(2)
        with col1:
            s_ds = st.date_input("Début*")
        with col2:
            s_de = st.date_input("Fin*")
        s_capacity = st.number_input("Capacité*", min_value=1, value=10, step=1)
        s_location = st.text_input("Lieu", "")
        s_notes = st.text_area("Notes", "")
        ok2 = st.form_submit_button("Enregistrer")
        if ok2:
            con.execute("""INSERT INTO sessions(title,kind,date_start,date_end,capacity,location,notes)
                           VALUES(?,?,?,?,?,?,?)""",
                        (s_title.strip(), s_kind, s_ds.isoformat(), s_de.isoformat(), int(s_capacity), s_location.strip(), s_notes.strip()))
            con.commit()
            st.success("Session créée.")
    st.divider()
    dfs = pd.read_sql_query("""SELECT id, title, kind, date_start, date_end, capacity, location
                               FROM sessions ORDER BY date_start""", con)
    st.dataframe(dfs, use_container_width=True)

# --- SALARIÉS ---
with tabs[2]:
    st.subheader("Ajouter un salarié")
    companies = pd.read_sql_query("SELECT id, name FROM companies ORDER BY name", con)
    if companies.empty:
        st.info("Ajoutez d'abord une entreprise.")
    else:
        with st.form("add_trainee"):
            t_company = st.selectbox("Entreprise*", options=companies["name"].tolist())
            t_ln = st.text_input("Nom*", "")
            t_fn = st.text_input("Prénom*", "")
            t_email = st.text_input("Email", "")
            t_phone = st.text_input("Téléphone", "")
            t_lastcert = st.date_input("Dernière certification/renouvellement (si connu)", value=None)
            ok3 = st.form_submit_button("Enregistrer")
            if ok3 and t_ln.strip() and t_fn.strip():
                cid = int(companies.loc[companies["name"]==t_company, "id"].iloc[0])
                last_str = t_lastcert.isoformat() if t_lastcert else None
                con.execute("""INSERT INTO trainees(company_id,last_name,first_name,email,phone,last_cert_date)
                               VALUES(?,?,?,?,?,?)""",
                            (cid, t_ln.strip(), t_fn.strip(), t_email.strip(), t_phone.strip(), last_str))
                con.commit()
                st.success("Salarié enregistré.")
    st.divider()
    dft = pd.read_sql_query("""
        SELECT t.id, c.name AS entreprise, t.last_name AS nom, t.first_name AS prénom,
               t.email, t.phone, t.last_cert_date AS derniere_cert,
               '' AS prochaine_MAC
        FROM trainees t JOIN companies c ON c.id=t.company_id
        ORDER BY c.name, t.last_name, t.first_name
    """, con)
    if not dft.empty:
        dft["prochaine_MAC"] = dft["derniere_cert"].apply(lambda d: next_mac_date(d, months=24))
    st.dataframe(dft, use_container_width=True)

# --- INSCRIPTIONS ---
with tabs[3]:
    st.subheader("Inscrire un salarié à une session")
    trainees = pd.read_sql_query("""
        SELECT t.id, c.name || ' — ' || t.last_name || ' ' || t.first_name AS label
        FROM trainees t JOIN companies c ON c.id=t.company_id
        ORDER BY c.name, t.last_name, t.first_name
    """, con)
    sessions = pd.read_sql_query("""
        SELECT id, title || ' ('||kind||') '||date_start AS label, kind FROM sessions ORDER BY date_start
    """, con)

    if trainees.empty or sessions.empty:
        st.info("Ajoutez d'abord des salariés et des sessions.")
    else:
        with st.form("enroll"):
            tr_label = st.selectbox("Salarié*", options=trainees["label"].tolist())
            se_label = st.selectbox("Session*", options=sessions["label"].tolist())
            ok4 = st.form_submit_button("Inscrire")
            if ok4:
                tr_id = int(trainees.loc[trainees["label"]==tr_label, "id"].iloc[0])
                se_id = int(sessions.loc[sessions["label"]==se_label, "id"].index[0])
                se_row = sessions.loc[sessions["label"]==se_label].iloc[0]
                sid = int(sessions.loc[sessions["label"]==se_label, "id"].iloc[0])

                # doublon ?
                dup = pd.read_sql_query(
                    "SELECT 1 FROM enrollments WHERE trainee_id=? AND session_id=?",
                    con, params=[tr_id, sid]
                )
                if not dup.empty:
                    st.warning("Déjà inscrit sur cette session.")
                else:
                    status = "confirmé" if session_free_slots(con, sid) > 0 else "attente"
                    con.execute("""INSERT INTO enrollments(trainee_id, session_id, status, created_at)
                                   VALUES(?,?,?,?)""",
                                (tr_id, sid, status, datetime.now().isoformat()))
                    con.commit()
                    st.success(f"Inscriptions enregistrée ({status}).")

    st.divider()
    st.markdown("### Inscriptions par session")
    sess_pick = st.selectbox("Session", options=sessions["label"].tolist() if not sessions.empty else [])
    if sess_pick:
        sid = int(sessions.loc[sessions["label"]==sess_pick, "id"].iloc[0])
        dfi = pd.read_sql_query("""
            SELECT e.id, e.status, c.name AS entreprise, t.last_name AS nom, t.first_name AS prénom, t.email, t.phone
            FROM enrollments e
            JOIN trainees t ON t.id=e.trainee_id
            JOIN companies c ON c.id=t.company_id
            WHERE e.session_id=?
            ORDER BY e.status, c.name, t.last_name, t.first_name
        """, con, params=[sid])
        st.caption(f"Places restantes: {session_free_slots(con, sid)}")
        st.dataframe(dfi, use_container_width=True)

        colA, colB = st.columns(2)
        with colA:
            if st.button("Exporter CSV"):
                dfi.to_csv("export_inscriptions.csv", index=False)
                st.success("Fichier export_inscriptions.csv généré dans l’espace de l’appli.")
        with colB:
            st.info("Astuce : utilisez le statut 'attente' automatiquement pour la surréservation. Passez en 'confirmé' quand une place se libère.")

# --- TABLEAUX & EXPORT ---
with tabs[4]:
    st.subheader("Tableaux de bord")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Sessions à venir**")
        d = pd.read_sql_query("""
            SELECT id, title, kind, date_start, date_end, capacity, location
            FROM sessions ORDER BY date_start
        """, con)
        st.dataframe(d, use_container_width=True)
    with col2:
        st.markdown("**Entreprises et effectifs inscrits**")
        q = pd.read_sql_query("""
            SELECT c.name AS entreprise, COUNT(e.id) AS inscrits
            FROM companies c
            LEFT JOIN trainees t ON t.company_id=c.id
            LEFT JOIN enrollments e ON e.trainee_id=t.id
            GROUP BY c.id
            ORDER BY inscrits DESC NULLS LAST
        """, con)
        st.dataframe(q, use_container_width=True)

st.caption("Paramétrage MAC par défaut : 24 mois. Modifiez dans le code si besoin.")
