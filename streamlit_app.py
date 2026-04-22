"""
TuriyaSkills Offer Agent — Streamlit UI for local and production testing.

Run:
    cd offer_agent
    .venv/Scripts/streamlit run streamlit_app.py

Requires: pip install streamlit requests
"""
import json
import os
import time
import base64
import uuid
import requests
import streamlit as st
import streamlit.components.v1 as components

# When running inside Docker, OFFER_API_BASE_URL points to the API container
_DEFAULT_BASE_URL = os.environ.get("OFFER_API_BASE_URL", "http://localhost:8000")

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="TuriyaSkills Offer Agent",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Sidebar — server config
# ---------------------------------------------------------------------------
with st.sidebar:
    st.title("📄 Offer Agent")
    st.divider()

    env = st.radio("Environment", ["Local (dev)", "Production"], index=0)
    if env == "Local (dev)":
        base_url = st.text_input("Base URL", value=_DEFAULT_BASE_URL)
    else:
        base_url = st.text_input("Base URL", value="https://", placeholder="https://api.yourdomain.com")

    base_url = base_url.rstrip("/")
    st.caption(f"API: `{base_url}`")
    st.divider()

    # Health check in sidebar
    if st.button("🔍 Health Check", use_container_width=True):
        try:
            r = requests.get(f"{base_url}/health", timeout=5)
            if r.status_code == 200:
                st.success(f"✅ {r.json().get('status', 'ok')}  v{r.json().get('version', '?')}")
            else:
                st.error(f"❌ {r.status_code}")
        except Exception as e:
            st.error(f"❌ Cannot reach server: {e}")

    st.divider()
    st.caption("Tabs → CTC Tools · Generate · Draft (+ E-Sign) · Tenant Setup")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def api_post(path: str, body: dict, timeout: int = 120) -> tuple[int, dict]:
    try:
        r = requests.post(f"{base_url}{path}", json=body, timeout=timeout)
        return r.status_code, _safe_json(r)
    except Exception as e:
        return 0, {"detail": str(e)}

def api_get(path: str) -> tuple[int, bytes, str]:
    """Returns (status, content_bytes, content_type)"""
    try:
        r = requests.get(f"{base_url}{path}", timeout=30)
        return r.status_code, r.content, r.headers.get("content-type", "")
    except Exception as e:
        return 0, b"", str(e)

def _safe_json(r):
    try:
        return r.json()
    except Exception:
        return {"raw": r.text}

def show_response(status: int, data: dict):
    if status == 0:
        st.error(f"Connection error: {data.get('detail')}")
    elif status >= 400:
        st.error(f"**{status}** — {data.get('detail', data)}")
    else:
        st.success(f"**{status} OK**")
        st.json(data)


def poll_job(status_url: str, spinner_text: str = "Running agent pipeline...") -> tuple[int, dict]:
    """
    Poll GET {status_url} every 4 seconds until status == done or error.
    Returns (http_status, result_dict) — same shape as api_post.
    """
    with st.spinner(f"{spinner_text} (this takes 1–3 minutes)"):
        for _ in range(60):   # max 4 min
            time.sleep(4)
            s, data = api_post_json_get(status_url)
            if s != 200:
                return s, data
            job_status = data.get("status")
            if job_status == "done":
                return 200, data.get("result") or {}
            if job_status == "error":
                return 500, {"detail": data.get("error", "Unknown error")}
    return 504, {"detail": "Timed out waiting for job to complete."}


def api_post_json_get(path: str) -> tuple[int, dict]:
    """GET that returns JSON (for polling status endpoint)."""
    try:
        r = requests.get(f"{base_url}{path}", timeout=10)
        return r.status_code, _safe_json(r)
    except Exception as e:
        return 0, {"detail": str(e)}


# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
tab_ctc, tab_gen, tab_draft, tab_setup = st.tabs([
    "💰 CTC Tools",
    "📝 Generate Offer",
    "✏️ Draft Editor",
    "🏢 Tenant Setup",
])


# ============================================================
# TAB 1 — CTC Tools
# ============================================================
with tab_ctc:
    st.header("CTC Tools")

    col1, col2 = st.columns(2)

    # --- Preview CTC ---
    with col1:
        st.subheader("Preview CTC (no Claude)")
        tenant_id_ctc = st.text_input("Tenant ID", value="demo", key="ctc_tenant")
        total_ctc = st.number_input("Annual CTC (₹)", value=1_200_000, step=100_000, key="ctc_amount")
        override_basic = st.number_input("Override: Basic (annual ₹, 0 = no override)", value=0, step=10000, key="ctc_override_basic")

        if st.button("Calculate Breakdown", use_container_width=True, key="ctc_calc"):
            overrides = {}
            if override_basic > 0:
                overrides["basic"] = float(override_basic)
            status, data = api_post("/offer/preview-ctc", {
                "tenant_id": tenant_id_ctc,
                "total_ctc": float(total_ctc),
                "overrides": overrides,
            })
            if status == 200:
                st.success("**200 OK**")
                # Summary table
                comps = data.get("components", {})
                rows = []
                for name, vals in comps.items():
                    rows.append({
                        "Component": name.replace("_", " ").title(),
                        "Monthly (₹)": f"{vals.get('monthly', 0):,.0f}",
                        "Annual (₹)": f"{vals.get('annual', 0):,.0f}",
                    })
                if rows:
                    st.caption("CTC Components")
                    st.table(rows)
                deductions = data.get("deductions", {})
                if deductions:
                    ded_rows = []
                    for name, vals in deductions.items():
                        ded_rows.append({
                            "Deduction": name.replace("_", " ").title(),
                            "Monthly (₹)": f"{vals.get('monthly', 0):,.0f}",
                            "Annual (₹)": f"{vals.get('annual', 0):,.0f}",
                        })
                    st.caption("Employee Deductions (not part of CTC)")
                    st.table(ded_rows)
                comp = data.get("compliance", {})
                if comp.get("labor_code_compliant"):
                    st.success(f"✅ Compliant — Basic is {comp.get('basic_pct_of_gross')}% of gross")
                else:
                    st.error(f"❌ Non-compliant — {comp.get('warnings')}")
                with st.expander("Full JSON"):
                    st.json(data)
            else:
                show_response(status, data)

    # --- CTC Advisor ---
    with col2:
        st.subheader("CTC Advisor (conversational)")

        if "advisor_session_id" not in st.session_state:
            st.session_state.advisor_session_id = str(uuid.uuid4())[:8]
        if "advisor_history" not in st.session_state:
            st.session_state.advisor_history = []

        tenant_id_adv = st.text_input("Tenant ID", value="demo", key="adv_tenant")
        sess_col, reset_col = st.columns([3, 1])
        with sess_col:
            st.caption(f"Session: `{st.session_state.advisor_session_id}`")
        with reset_col:
            if st.button("New Session", key="adv_reset"):
                st.session_state.advisor_session_id = str(uuid.uuid4())[:8]
                st.session_state.advisor_history = []
                st.rerun()

        # Chat history
        chat_container = st.container(height=300)
        with chat_container:
            for msg in st.session_state.advisor_history:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

        user_msg = st.chat_input("Ask about salary… e.g. 'Show me 18L breakdown'", key="adv_input")
        if user_msg:
            st.session_state.advisor_history.append({"role": "user", "content": user_msg})
            with st.spinner("Calculating..."):
                status, data = api_post("/offer/ctc-advisor", {
                    "tenant_id": tenant_id_adv,
                    "session_id": st.session_state.advisor_session_id,
                    "message": user_msg,
                    "overrides": {},
                })
            if status == 200:
                reply = data.get("explanation", "No explanation returned.")
                st.session_state.advisor_history.append({"role": "assistant", "content": reply})
                breakdown = data.get("breakdown", {})
                if breakdown.get("annual_ctc"):
                    st.session_state.advisor_history[-1]["_breakdown"] = breakdown
            else:
                err = data.get("detail", str(data))
                st.session_state.advisor_history.append({"role": "assistant", "content": f"❌ Error: {err}"})
            st.rerun()


# ============================================================
# TAB 2 — Generate Offer
# ============================================================
with tab_gen:
    st.header("Generate Offer Document")

    with st.form("gen_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            g_tenant   = st.text_input("Tenant ID", value="demo")
            g_req_id   = st.text_input("Request ID", value="test-001")
            g_doc_type = st.selectbox("Document Type", ["LOI", "APPOINTMENT_LETTER", "CTC_BREAKDOWN"])
            g_ctc      = st.number_input("Annual CTC (₹)", value=1_200_000, step=100_000)
            g_offer_no = st.text_input("Offer Number (optional)", value="", placeholder="e.g. TT/HR/OL/FT/2025-26/000009 — leave blank to auto-generate")

        with col2:
            st.markdown("**Candidate**")
            g_cand_id   = st.text_input("Candidate ID", value="cand-001")
            g_cand_name = st.text_input("Name", value="Ravi Shankar")
            g_salutation = st.selectbox("Salutation", ["Mr.", "Ms.", "Dr."])
            g_desig      = st.text_input("Designation", value="Senior Software Engineer")
            g_dept       = st.text_input("Department", value="Engineering")
            g_joining    = st.date_input("Joining Date", value=None)
            g_email      = st.text_input("Email", value="ravi.shankar@example.com")
            g_address    = st.text_area("Address", value="12, Lake View Apts\nBangalore 560001", height=80)
            g_mobile     = st.text_input("Mobile", value="9876543210")

        with col3:
            st.markdown("**Job & User**")
            g_job_id   = st.text_input("Job ID", value="job-001")
            g_mrf_id   = st.text_input("MRF ID", value="MRF-2026-001")
            g_hr_id    = st.text_input("HR User ID", value="hr-01")
            g_hr_role  = st.selectbox("HR Role", ["RECRUITER", "HRBP", "CNBD"])

            st.markdown("**Options**")
            g_joining_bonus = st.checkbox("Include Joining Bonus")
            g_bonus_amt     = st.number_input("Joining Bonus (₹)", value=0, step=10000, disabled=not g_joining_bonus)
            g_np_buyout     = st.checkbox("Notice Period Buyout")
            g_np_limit      = st.number_input("Buyout Limit (₹)", value=0, step=10000, disabled=not g_np_buyout)

        submitted = st.form_submit_button("🚀 Generate Offer", use_container_width=True)

    if submitted:
        body = {
            "tenant_id":    g_tenant,
            "request_id":   g_req_id,
            "offer_number": g_offer_no or None,
            "candidate": {
                "id":           g_cand_id,
                "name":         g_cand_name,
                "salutation":   g_salutation,
                "designation":  g_desig,
                "department":   g_dept,
                "joining_date": str(g_joining) if g_joining else "2026-04-15",
                "email":        g_email,
                "address":      g_address,
                "mobile":       g_mobile,
            },
            "job": {"id": g_job_id, "mrf_id": g_mrf_id},
            "total_ctc":      float(g_ctc),
            "document_type":  g_doc_type,
            "requesting_user": {"id": g_hr_id, "role": g_hr_role},
            "overrides": {},
            "options": {
                "include_joining_bonus":      g_joining_bonus,
                "joining_bonus_amount":       float(g_bonus_amt) if g_joining_bonus else None,
                "notice_period_buyout":       g_np_buyout,
                "notice_period_buyout_limit": float(g_np_limit) if g_np_buyout else None,
            },
        }

        status, job = api_post("/offer/generate", body, timeout=15)
        if status == 202:
            status, data = poll_job(job["status_url"], "Generating offer...")
        else:
            data = job

        if status == 200:
            st.success("**200 OK** — Offer generated")
            col_a, col_b = st.columns(2)
            with col_a:
                preview_url = data.get("draft_preview_url", "")
                if preview_url:
                    st.info(f"Draft preview ready → **{preview_url}**")
                    st.link_button("🔗 Open Draft Preview", f"{base_url}{preview_url}")
                dl_url = data.get("pdf_download_url", "")
                if dl_url and dl_url.startswith("file://"):
                    fname = dl_url.split("/")[-1]
                    st.caption(f"DOCX: `{fname}`")
                    if st.button(f"⬇ Download {fname}", key="gen_dl"):
                        s2, content, ct = api_get(f"/dev/download/{fname}")
                        if s2 == 200:
                            st.download_button("Save DOCX", content, file_name=fname,
                                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                elif dl_url:
                    st.link_button("⬇ Download DOCX (S3)", dl_url)

            with col_b:
                salary = data.get("salary_result", {})
                if salary:
                    st.metric("Annual CTC", f"₹{salary.get('annual_ctc', 0):,.0f}")
                    st.metric("Monthly Gross", f"₹{salary.get('gross_monthly', 0):,.0f}")
                    st.metric("Basic Monthly", f"₹{salary.get('basic_monthly', 0):,.0f}")

            with st.expander("Full response JSON"):
                st.json(data)

            # Persist request_id for Draft tab
            st.session_state["last_request_id"] = g_req_id
        else:
            show_response(status, data)


# ============================================================
# TAB 3 — Draft Editor
# ============================================================
with tab_draft:
    st.header("Draft Editor")

    if "draft_request_id" not in st.session_state:
        st.session_state.draft_request_id = st.session_state.get("last_request_id", "test-001")

    top_col1, top_col2 = st.columns([3, 1])
    with top_col1:
        req_id = st.text_input("Request ID", value=st.session_state.draft_request_id, key="draft_req_id_input")
        st.session_state.draft_request_id = req_id
    with top_col2:
        st.markdown("&nbsp;", unsafe_allow_html=True)  # spacer
        open_preview = st.button("🔗 Open Preview in Browser", use_container_width=True)
        if open_preview:
            st.markdown(f'<meta http-equiv="refresh" content="0; url={base_url}/offer/{req_id}/draft/preview">',
                        unsafe_allow_html=True)

    # Preview embed
    st.subheader("Preview")
    preview_col, controls_col = st.columns([3, 2])

    with preview_col:
        if st.button("🔄 Load / Refresh Preview", key="draft_refresh"):
            status, content, ct = api_get(f"/offer/{req_id}/draft/preview")
            if status == 200 and "html" in ct:
                st.session_state["draft_html_cache"] = content.decode("utf-8", errors="replace")
            elif status == 404:
                st.error("No draft found. Generate an offer first.")
            else:
                st.error(f"Error {status}")

        if "draft_html_cache" in st.session_state:
            components.html(st.session_state["draft_html_cache"], height=600, scrolling=True)
        else:
            st.info("Click **Load / Refresh Preview** to view the draft.")

    with controls_col:
        # Feedback
        st.subheader("Feedback")
        feedback_examples = [
            "Change probation to 6 months",
            "Remove the Sodexo clause",
            "Change notice period to 2 months",
            "Add a non-compete clause",
            "Change joining date to 2026-06-01",
            "Replace 'Dear Candidate' with 'Dear Mr. Ravi Shankar'",
        ]
        example_pick = st.selectbox("Quick examples", ["(type your own)"] + feedback_examples, key="draft_example")
        feedback_text = st.text_area(
            "Feedback",
            value=example_pick if example_pick != "(type your own)" else "",
            height=120,
            key="draft_fb_text",
        )
        if st.button("✏️ Apply Feedback", use_container_width=True, key="draft_apply"):
            if not feedback_text.strip():
                st.warning("Enter feedback first.")
            else:
                with st.spinner("Applying feedback..."):
                    status, data = api_post(f"/offer/{req_id}/draft/feedback", {"feedback": feedback_text})
                if status == 200:
                    st.success(f"✅ Version {data.get('version')} — refresh preview")
                    # Auto-refresh preview
                    s2, content, ct = api_get(f"/offer/{req_id}/draft/preview")
                    if s2 == 200:
                        st.session_state["draft_html_cache"] = content.decode("utf-8", errors="replace")
                    st.rerun()
                else:
                    show_response(status, data)

        st.divider()

        # Accept LOI
        st.subheader("Accept LOI")
        accept_name = st.text_input("Accepted by (candidate name)", key="accept_name")
        accept_date = st.date_input("Acceptance date", key="accept_date")
        if st.button("✅ Accept LOI → Generate Appointment Letter", use_container_width=True, key="accept_btn"):
            if not accept_name:
                st.warning("Enter candidate name.")
            else:
                status, job = api_post(f"/offer/loi/{req_id}/accept", {
                    "accepted_by": accept_name,
                    "acceptance_date": str(accept_date),
                }, timeout=15)
                if status == 202:
                    status, data = poll_job(job["status_url"], "Generating Appointment Letter...")
                else:
                    data = job
                if status == 200:
                    new_id = data.get("request_id", f"{req_id}-appt")
                    st.success(f"✅ Appointment Letter ready — request_id: `{new_id}`")
                    st.session_state.draft_request_id = new_id
                    st.rerun()
                else:
                    show_response(status, data)

        st.divider()

        # Finalize
        st.subheader("Finalize")
        if st.button("🏁 Finalize → DOCX + PDF", use_container_width=True, key="draft_finalize"):
            with st.spinner("Generating DOCX and PDF... (20–60 seconds)"):
                status, data = api_post(f"/offer/{req_id}/draft/finalize", {}, timeout=180)
            if status == 200:
                st.success(f"✅ Version {data.get('version')} finalized")

                docx_url = data.get("docx_download_url", "")
                pdf_url  = data.get("pdf_download_url", "")

                # DOCX download
                if docx_url.startswith("file://"):
                    docx_fname = docx_url.split("/")[-1]
                    s2, docx_bytes, _ = api_get(f"/dev/download/{docx_fname}")
                    if s2 == 200:
                        st.download_button(
                            "⬇ Download DOCX",
                            docx_bytes,
                            file_name=docx_fname,
                            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            use_container_width=True,
                        )
                elif docx_url:
                    st.link_button("⬇ Download DOCX (S3)", docx_url, use_container_width=True)

                # PDF download
                if pdf_url.startswith("file://"):
                    pdf_fname = pdf_url.split("/")[-1]
                    s2, pdf_bytes, _ = api_get(f"/dev/download/pdf/{pdf_fname}")
                    if s2 == 200:
                        st.download_button(
                            "⬇ Download PDF",
                            pdf_bytes,
                            file_name=pdf_fname,
                            mime="application/pdf",
                            use_container_width=True,
                        )
                elif pdf_url:
                    st.link_button("⬇ Download PDF (S3)", pdf_url, use_container_width=True)

                with st.expander("Response"):
                    st.json(data)
            else:
                show_response(status, data)



# ============================================================
# TAB 4 — Tenant Setup
# ============================================================
with tab_setup:
    st.header("Tenant Setup")
    st.caption("Onboard a new tenant by providing company info or uploading an HR document. Claude extracts config and asks follow-up questions.")

    # Session init
    if "setup_session_id" not in st.session_state:
        st.session_state.setup_session_id = f"setup-{str(uuid.uuid4())[:6]}"
    if "setup_tenant_id" not in st.session_state:
        st.session_state.setup_tenant_id = ""
    if "setup_history" not in st.session_state:
        st.session_state.setup_history = []
    if "setup_config" not in st.session_state:
        st.session_state.setup_config = {}
    if "setup_missing" not in st.session_state:
        st.session_state.setup_missing = []
    if "setup_confirmed" not in st.session_state:
        st.session_state.setup_confirmed = False

    # --- Start session ---
    start_col, status_col = st.columns([3, 2])

    with start_col:
        with st.expander("▶ Start / Restart Session", expanded=not st.session_state.setup_history):
            new_tenant_id   = st.text_input("Tenant ID (new company slug)", value="newco", key="setup_new_tid")
            new_session_id  = st.text_input("Session ID", value=st.session_state.setup_session_id, key="setup_new_sid")
            initial_text    = st.text_area(
                "Company info (paste policy text, or describe your salary structure)",
                height=120,
                placeholder="E.g. We are Acme India. Basic 50% of gross, HRA 20%, Special Allowance 30%. Labor code india_legacy. Min basic 40%, PF cap 1800, gratuity 4.81%. Signatory: Vikram Nair, VP HR.",
                key="setup_init_text",
            )

            uploaded_file = st.file_uploader("Or upload HR policy document (PDF / image)", type=["pdf", "png", "jpg", "jpeg"], key="setup_upload")

            if st.button("🚀 Start Setup", use_container_width=True, key="setup_start_btn"):
                # Reset local state
                st.session_state.setup_session_id = new_session_id
                st.session_state.setup_tenant_id  = new_tenant_id
                st.session_state.setup_history    = []
                st.session_state.setup_config     = {}
                st.session_state.setup_missing    = []
                st.session_state.setup_confirmed  = False

                body: dict = {
                    "tenant_id":  new_tenant_id,
                    "session_id": new_session_id,
                    "initial_text": initial_text or None,
                }

                if uploaded_file is not None:
                    file_bytes = uploaded_file.read()
                    mime = uploaded_file.type or "application/pdf"
                    body["document_base64"]    = base64.b64encode(file_bytes).decode()
                    body["document_mime_type"] = mime

                with st.spinner("Extracting config... (may take 15–30 seconds)"):
                    status, data = api_post("/tenant/setup/start", body)

                if status == 200:
                    st.session_state.setup_history.append({"role": "assistant", "content": data.get("reply", "")})
                    st.session_state.setup_config  = data.get("extracted_config", {})
                    st.session_state.setup_missing = data.get("missing_fields", [])
                    st.rerun()
                else:
                    show_response(status, data)

    with status_col:
        if st.session_state.setup_config:
            missing = st.session_state.setup_missing
            if not missing:
                st.success("✅ All required fields filled")
            else:
                st.warning(f"**{len(missing)} fields still needed:**")
                for f in missing:
                    st.markdown(f"  - `{f}`")

            if st.session_state.setup_confirmed:
                st.success("🎉 Confirmed and saved to Frappe")

    # --- Chat ---
    if st.session_state.setup_history:
        st.divider()
        chat_col, config_col = st.columns([3, 2])

        with chat_col:
            st.subheader(f"Session: `{st.session_state.setup_session_id}`")

            # Display conversation
            chat_box = st.container(height=350)
            with chat_box:
                for msg in st.session_state.setup_history:
                    with st.chat_message(msg["role"]):
                        st.markdown(msg["content"])

            if not st.session_state.setup_confirmed:
                user_reply = st.chat_input("Answer Claude's question…", key="setup_chat_input")
                if user_reply:
                    st.session_state.setup_history.append({"role": "user", "content": user_reply})
                    with st.spinner("Processing..."):
                        status, data = api_post(
                            f"/tenant/setup/{st.session_state.setup_session_id}/chat",
                            {"message": user_reply},
                        )
                    if status == 200:
                        st.session_state.setup_history.append({"role": "assistant", "content": data.get("reply", "")})
                        st.session_state.setup_config  = data.get("extracted_config", {})
                        st.session_state.setup_missing = data.get("missing_fields", [])
                        st.rerun()
                    else:
                        err = data.get("detail", str(data))
                        st.session_state.setup_history.append({"role": "assistant", "content": f"❌ Error: {err}"})
                        st.rerun()
            else:
                st.info("Session confirmed. Start a new session to configure another tenant.")

        with config_col:
            st.subheader("Extracted Config")

            # Preview button
            if st.button("🔍 Validate Config", use_container_width=True, key="setup_preview_btn"):
                try:
                    r = requests.get(f"{base_url}/tenant/setup/{st.session_state.setup_session_id}/preview", timeout=10)
                    vdata = r.json()
                    if vdata.get("ready_to_confirm"):
                        st.success("✅ Ready to confirm!")
                    else:
                        errs = vdata.get("validation_errors", [])
                        miss = vdata.get("missing_fields", [])
                        if errs:
                            st.error("Validation errors:\n" + "\n".join(errs))
                        if miss:
                            st.warning("Still missing:\n" + "\n".join(miss))
                    with st.expander("Full extracted config"):
                        st.json(vdata.get("extracted_config", {}))
                except Exception as e:
                    st.error(str(e))

            st.json(st.session_state.setup_config, expanded=False)

            st.divider()

            # Save Draft button — always available once any config is extracted
            if st.session_state.setup_config and not st.session_state.setup_confirmed:
                if st.button("💾 Save Draft to Frappe", use_container_width=True, key="setup_save_draft_btn"):
                    with st.spinner("Saving draft..."):
                        try:
                            r = requests.post(
                                f"{base_url}/tenant/setup/{st.session_state.setup_session_id}/save-draft",
                                timeout=30,
                            )
                            ddata = r.json()
                        except Exception as e:
                            ddata = {"detail": str(e)}
                            r = type("R", (), {"status_code": 0})()
                    if r.status_code == 200:
                        action = "Updated" if ddata.get("is_update") else "Created"
                        st.success(f"✅ {action} draft: `{ddata.get('frappe_doc_name')}`")
                    else:
                        st.error(f"**{r.status_code}** — {ddata.get('detail', ddata)}")

            st.divider()

            # Confirm button — only when all required fields are done
            if not st.session_state.setup_confirmed:
                if not st.session_state.setup_missing:
                    if st.button("✅ Confirm & Activate in Frappe", use_container_width=True,
                                 type="primary", key="setup_confirm_btn"):
                        with st.spinner("Saving to Frappe..."):
                            try:
                                r = requests.post(
                                    f"{base_url}/tenant/setup/{st.session_state.setup_session_id}/confirm",
                                    timeout=30,
                                )
                                cdata = r.json()
                            except Exception as e:
                                cdata = {"detail": str(e)}
                                r = type("R", (), {"status_code": 0})()

                        if r.status_code == 200:
                            st.success(f"✅ Activated! Frappe doc: `{cdata.get('frappe_doc_name')}`")
                            st.session_state.setup_confirmed = True
                            st.rerun()
                        else:
                            st.error(f"**{r.status_code}** — {cdata.get('detail', cdata)}")
                else:
                    st.button(
                        f"✅ Confirm & Activate ({len(st.session_state.setup_missing)} fields still needed)",
                        use_container_width=True, disabled=True, key="setup_confirm_disabled",
                    )
