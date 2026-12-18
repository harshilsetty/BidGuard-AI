# 🛡️ BidGuard AI

**Evidence-Grounded AI Procurement & Bid Compliance Verification Platform**

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Next.js-15-000000?style=for-the-badge&logo=nextdotjs&logoColor=white" alt="Next.js 15">
  <img src="https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169E1?style=for-the-badge&logo=postgresql&logoColor=white" alt="PostgreSQL 16 + pgvector">
  <img src="https://img.shields.io/badge/NVIDIA%20NIM-Nemotron%20%26%20LLM-76B900?style=for-the-badge&logo=nvidia&logoColor=white" alt="NVIDIA NIM">
  <img src="https://img.shields.io/badge/License-Apache%202.0-1F4E9E?style=for-the-badge" alt="Apache 2.0 License">
</p>

<p align="center">
  <em>AI assists. Evidence explains. Rules verify. Humans decide.</em>
</p>

---

## Live Platform Walkthrough

<p align="center">
  <img src="docs/media/demo-preview.gif" alt="BidGuard AI Live Walkthrough" width="100%">
</p>

<p align="center">
  <a href="docs/media/demo-walkthrough.mp4"><strong>Watch Full HD Walkthrough (MP4)</strong></a>
</p>

---

## Overview

BidGuard AI is an enterprise-ready, evidence-grounded procurement compliance decision-support platform designed for public e-marketplace (GeM) and complex tender evaluations. Rather than delegating procurement decisions to opaque LLM summaries, the platform strictly separates **evidence retrieval**, **deterministic rule validation**, and **human-in-the-loop adjudication**:

- **Document Ingestion & OCR** — Page-anchored PDF extraction (`PyMuPDF`) with scanned-document OCR fallback (`Tesseract`) and SHA-256 provenance tracking.
- **Semantic Evidence Retrieval** — 2048-dimensional embeddings (`NVIDIA Nemotron` / `pgvector` & `ChromaDB`) retrieve top-K candidate evidence snippets per tender clause.
- **Deterministic Rule Engine** — Explicit Python rules (`NUMERIC_MIN`, `NUMERIC_MAX`, `DOC_REQUIRED`) perform all threshold math and shortfall calculations with zero LLM arithmetic.
- **Cross-Document Contradiction Detection** — Conflicting claims across bidder documents (e.g., self-declaration vs. CA-audited turnover certificate) are surfaced explicitly as `REVIEW` instead of silently picking a value.
- **Tri-State Verdicts (`PASS` / `FAIL` / `REVIEW`)** — Missing or ambiguous evidence is never hallucinated; it routes directly to procurement officer inspection.
- **Multi-Source Statutory Verification Layer** — Orchestrates 11 modeled statutory authority adapters (GSTN, Udyam MSME, MCA, Income Tax / CBDT, Make in India, CPPP Debarment, DPIIT, EPFO, ESIC, NSIC, DigiLocker) using clearly labeled synthetic fixtures.
- **Multi-Tenant Security & Auditability** — In-memory JWT + rotating HttpOnly refresh cookies, 5-role RBAC, PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY`), stale-worker fencing, and an append-only immutable audit trail.

> **Synthetic Data & Sandbox Notice:** Demonstration tender records, bidder proposals, and statutory registry fixtures included in this repository are **synthetic demonstration datasets**. BidGuard AI does not claim live production connectivity to restricted government portals (GeM, GSTN, MCA21, CBDT, Udyam, EPFO, ESIC, or DigiLocker). The system provides **decision support**; final procurement determinations remain with authorized human officers.

---

## System Architecture

![BidGuard AI Architecture Workflow](docs/media/bidguard_architecture_workflow.png)

### Hybrid Verification Pipeline

```mermaid
flowchart TD
    A["Tender NIT PDF"] --> B["PyMuPDF / OCR Ingestion"]
    C["Bidder Proposal Dossiers"] --> D["Page-Anchored Chunking & SHA-256"]
    B --> E["Structured Requirement Extraction"]
    D --> F["2048-d Embeddings (pgvector / ChromaDB)"]
    E --> G["Semantic Evidence Retrieval"]
    F --> G
    G --> H["Structured AI Interpretation"]
    H --> I["Deterministic Python Rule Engine"]
    D --> J["Cross-Document Contradiction Detector"]
    I --> K["Tri-State Verdict: PASS / FAIL / REVIEW"]
    J --> K
    K --> L["Statutory Adapter Orchestrator"]
    L --> M["Next.js Officer Cockpit & Evidence Drawer"]
    M --> N["Human Adjudication & Immutable Audit Log"]
```

### Decision-Support Boundary

| Layer | Technology | Responsibility |
|---|---|---|
| **Frontend Cockpit** | Next.js 15, React, TypeScript, Tailwind CSS | Tender workspace, comparative matrix, slide-over evidence drawer, adjudication UI |
| **API & Orchestration** | FastAPI, Pydantic v2, SQLAlchemy (asyncpg) | REST contracts (`/api/v1/*`), RBAC enforcement, async processing job worker |
| **Storage & Vector Search** | PostgreSQL 16 + `pgvector`, ChromaDB | Multi-tenant RLS isolation, 2048-d embeddings, append-only audit logs |
| **AI & Extraction** | NVIDIA NIM (`openai/gpt-oss-20b`, `nemotron-3.5-embed-1b`), Google GenAI adapter | Structured requirement extraction, semantic retrieval, evidence mapping |
| **PDF & OCR** | PyMuPDF (`fitz`), Tesseract | Digital text extraction and scanned-page OCR fallback |
| **Verification Core** | Deterministic Python rules | Numeric thresholds, temporal debarment windows, contradiction flagging |

---

## UI & Workflow Gallery

### Core Officer Workflows

| Procurement Dashboard & Active Tenders | Extracted Tender Requirements & Rule Contracts |
|---|---|
| ![Procurement Dashboard](docs/media/01_dashboard_tenders.png) | ![Extracted Tender Clauses](docs/media/03_tender_clauses_extracted.png) |
| *Active tender overview, engine health telemetry, and benchmark scenario launcher.* | *Normalized mandatory clauses with `NUMERIC_MIN`, `NUMERIC_MAX`, and `DOC_REQUIRED` rules.* |

| Verification Intelligence & Risk Queue | Comparative Compliance Matrix |
|---|---|
| ![Compliance Matrix Overview](docs/media/05_compliance_matrix_overview.png) | ![Compliance Matrix Table](docs/media/06_compliance_matrix_table.png) |
| *100-point risk scoring, debarment checks, and statutory authority provenance.* | *Side-by-side `PASS` / `FAIL` / `REVIEW` evaluation across all tender criteria.* |

| Slide-Over Evidence Drawer & Citations | Officer Adjudication & Immutable Audit Trail |
|---|---|
| ![Evidence Drawer Citations](docs/media/07_evidence_drawer_citations.png) | ![Officer Adjudication and Audit Trail](docs/media/08_ai_recommendation_audit_trail.png) |
| *Clause-scoped contradiction inspection linking exact source quotes and page numbers.* | *Mandatory officer justification, override controls, and append-only audit history.* |

### Additional Platform Views

| Workflow | Preview |
|---|---|
| **Tender NIT Upload Station** — PDF ingestion and automated clause extraction setup | [02_tender_upload_station.png](docs/media/02_tender_upload_station.png) |
| **Bidder Proposal & Document Workspace** — Multi-bidder dossier ingestion and chunk status | [04_bidder_proposals_documents.png](docs/media/04_bidder_proposals_documents.png) |
| **Synthetic Statutory Data Explorer** — Multi-registry inspector across modeled fixtures | [09_mock_statutory_explorer.png](docs/media/09_mock_statutory_explorer.png) |
| **FastAPI OpenAPI Reference** — Typed `/api/v1/*` endpoint documentation | [10_fastapi_openapi_docs.png](docs/media/10_fastapi_openapi_docs.png) |

---

## Reference Scenario (`GEM/2026/B/8912450`)

The repository includes a deterministic reference scenario (*Server Compute Infrastructure & Datacenter Equipment Procurement*) demonstrating all three verification outcomes across three synthetic bidder profiles:

| Bidder | Outcome Profile | Key Verification Behavior |
|---|---|---|
| **Enterprise Tech Solutions Ltd** | `11 PASS` | Satisfies all technical, financial, experience, and delivery thresholds (e.g., 64 cores >= 64 cores). |
| **Legacy Hardware Trading Co** | `1 PASS · 9 FAIL · 1 REVIEW` | Deterministic shortfall flags (e.g., observed ₹2.1 Cr turnover vs. mandatory ₹5.0 Cr minimum = ₹2.9 Cr shortfall). |
| **Apex System Integrators** | `3 PASS · 5 FAIL · 3 REVIEW` | Surfaces cross-document contradictions (e.g., ₹8.0 Cr self-declaration vs. ₹3.65 Cr CA certificate) for human review. |

---

## Repository Structure

```text
BidGuard-AI/
├── .github/
│   ├── ISSUE_TEMPLATE/             # Issue templates
│   ├── ISSUES/                     # Architecture issue notes
│   ├── workflows/ci.yml            # Backend pytest & Next.js build CI pipeline
│   └── pull_request_template.md
├── ai-engine/                      # Standalone AI extraction, RAG & matcher modules
│   ├── adapters/                   # LLM provider adapters
│   ├── extractors/                 # PDF, requirement, and evidence extractors
│   ├── matcher/                    # Semantic matcher & deterministic rule validator
│   ├── rag/                        # Retriever & vector store wrappers
│   └── schemas.py
├── backend/                        # FastAPI backend service
│   ├── alembic/                    # Database migrations (0001..0017, RLS & audit triggers)
│   ├── app/
│   │   ├── api/v1/                 # Auth, tenders, bidders, evaluations, statutory, audit
│   │   ├── core/                   # Settings, async/sync DB, JWT security
│   │   ├── models/                 # SQLAlchemy models
│   │   ├── schemas/                # Pydantic v2 request/response contracts
│   │   └── services/               # Extraction, compliance engine, scoring, OCR, verification
│   ├── mock_data/                  # Synthetic statutory registry fixtures
│   ├── sample_data/                # Sample procurement payloads
│   ├── seed_golden_demo.py         # Deterministic reference scenario seeder
│   └── requirements.txt
├── data/                           # Data strategy & synthetic benchmark documents
│   ├── sample/
│   └── synthetic/
├── docker/                         # Backend/frontend Dockerfiles, Caddyfile, prod compose
├── docs/
│   ├── api/                        # API & frontend integration contracts
│   ├── architecture/               # System architecture, schema, and data-flow docs
│   ├── decisions/                  # Architecture decision records
│   ├── demo/                       # Walkthrough & reference scenario guides
│   ├── media/                      # Demo GIF/MP4, architecture diagram & UI screenshots
│   └── DEPLOYMENT.md               # Production deployment & operational runbook
├── frontend/                       # Next.js 15 TypeScript web application
│   ├── src/
│   │   ├── app/                    # App Router pages (tenders, compliance, audit, mock-data)
│   │   ├── components/             # AppShell, EvidenceDrawer, Compliance panels
│   │   ├── context/                # AuthContext
│   │   └── lib/                    # Typed API client, RBAC helpers, readiness state
│   └── tests/                      # Frontend unit & RBAC contract tests
├── scripts/                        # Dev setup, API check & lint/test runners
├── tests/e2e/                      # End-to-end procurement flow tests
├── .env.example                    # Local environment configuration template
├── .env.production.example         # Production environment configuration template
├── docker-compose.yml              # Local multi-container stack
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── LICENSE
└── SECURITY.md
```

---

## Quick Start

### Prerequisites

- **Docker & Docker Compose** (recommended for full-stack startup)
- Or for local development: **Python 3.11+**, **Node.js 20+**, **PostgreSQL 16** with `pgvector`

### 1. Clone & Configure

```bash
git clone https://github.com/harshilsetty/BidGuard-AI.git
cd BidGuard-AI
cp .env.example .env
```

### 2. Run with Docker Compose

```bash
docker compose up --build
```

Services started by `docker-compose.yml`:

| Service | Address |
|---|---|
| **Next.js Frontend** | `http://localhost:3000` |
| **FastAPI Backend** | `http://localhost:8000` |
| **OpenAPI / Swagger Docs** | `http://localhost:8000/docs` |
| **ChromaDB** | `http://localhost:8001` |
| **PostgreSQL 16 (`pgvector`)** | `localhost:5432` |

### 3. Local Development Setup

#### Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python seed_golden_demo.py
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

#### Frontend

```bash
cd frontend
npm install
npm run dev
```

---

## Verification & Quality Checks

Run automated backend, end-to-end, and frontend build checks locally:

```bash
# Backend verification suite (from backend/)
cd backend
pytest -v

# End-to-end procurement flow tests (from repo root)
pytest tests/e2e/test_procurement_flow.py -v

# Frontend typecheck, unit tests, and production build (from frontend/)
cd frontend
npx tsc --noEmit
npm test
npm run build
```

For production deployment procedures and PostgreSQL RLS hardening, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). For vulnerability reporting, see [SECURITY.md](SECURITY.md).

---

## License

Distributed under the Apache License 2.0. See [LICENSE](LICENSE) for full terms.
