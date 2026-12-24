# Draft Legal, Privacy & Tax Disclaimers

> **IMPORTANT NOTICE:** These documents are **starter engineering drafts only**. They do **not** constitute legal advice and do **not** claim regulatory compliance, certification, or approval under the Digital Personal Data Protection (DPDP) Act, 2023, Income-tax Act, 1961, or any other law. Have a qualified Indian legal professional and Chartered Accountant review and finalize every section before opening this application to real public users.

---

## 1. Tax Calculation Disclaimer (Draft)

- Tax calculations, regime comparisons, deduction checks, and optimisation scenarios provided by this application are **informational estimates** based solely on the financial figures entered by the user and the FY 2025–26 (AY 2026–27) rule configuration (`FY2025-26-FA2025-v1.0`).
- Accuracy depends entirely on complete and accurate user inputs. Omitted income, misclassified assets, revised notifications, CBDT circulars, or special provisions (e.g., AMT, DTAA, clubbing, carry-forward losses, complex business taxation) may materially change actual tax liability.
- Future tax projections and What-If simulations are **hypothetical estimates**, not final tax liabilities or guaranteed savings.
- This application is **not** affiliated with the Income Tax Department of India, CBDT, or the Government of India, and does **not** file returns on your behalf. Always verify final figures on the official portal ([incometax.gov.in](https://www.incometax.gov.in)) or with a qualified Chartered Accountant before filing.

---

## 2. AI Assistant Disclaimer (Draft)

- The AI Tax Assistant provides general educational explanations powered by a configurable local LLM (Ollama) when available.
- **Zero AI Tax Arithmetic:** Official tax figures shown in the app are produced by the deterministic Python calculation engine, not by the AI model.
- AI-generated explanations may still contain inaccuracies, simplifications, or outdated wording. Never rely on AI output as a substitute for official statutory text or personalised advice from a licensed tax professional.
- Voice input/output features use your browser's built-in Web Speech API; audio is never uploaded to or stored by this application server. Note that some browsers may send microphone audio to their own vendor speech-recognition servers under the browser vendor's privacy terms.

---

## 3. Financial Data Handling Notice (Draft)

- **Data Minimisation:** The application intentionally avoids collecting PAN, Aadhaar, bank account numbers, IFSC codes, or medical documents.
- **Collected Categories:** Account profile (`full_name`, `email`, hashed password, optional DOB/phone, residential status, employment type), user-entered income records, deduction entries & eligibility metadata, saved calculation snapshots, AI chat messages, and generated PDF report metadata.
- **Access Isolation:** Every financial record is linked to your user account and verified server-side on read, update, download, and deletion.
- **External AI Protection:** Private financial records are **not** transmitted to paid third-party AI APIs. If local Ollama is enabled by the operator, prompts stay within the configured private host network.

---

## 4. Privacy Policy (Draft)

- **Purpose:** Entered information is processed strictly to provide income tracking, tax estimation, regime comparison, deduction analysis, analytics, PDF report generation, and optional AI explanations requested by the user.
- **Security Controls:** Passwords are stored as `scrypt` hashes (never plain text); sessions use `HttpOnly`, `SameSite=Lax`, and `Secure` (HTTPS staging/prod) cookies; CSRF protection, SQL parameterization, output escaping, private report storage outside static folders, and `Cache-Control: no-store` headers are applied. No system is completely immune to risk.
- **Cookies:** Essential session/authentication/CSRF cookies only. No third-party advertising trackers. *(Note: if CDN assets for Chart.js or Google Fonts remain enabled, those CDNs receive standard HTTP request metadata such as IP address and User-Agent; self-host them if strict zero-third-party-request guarantees are needed.)*
- **Data Sharing:** We do not sell user financial data. Data is disclosed only if required by applicable law or lawful government order.
- **User Rights & DPDP Act 2023 Review Items:** Before public launch, legal counsel should verify and add:
  1. Named Data Fiduciary identity, registered address, and Grievance Officer contact details.
  2. Explicit granular consent capture, consent withdrawal flow, and notice language requirements.
  3. Formal procedures for data access, correction, erasure, and nomination rights.
  4. Cross-border transfer disclosures (if hosted outside India) and breach-notification timelines.
  5. Children's data / age-gating confirmation (18+ taxpayer declaration).

---

## 5. Data Retention & Deletion Policy (Draft)

- **Account & Financial Records:** Retained while the user's account remains active so historical financial-year comparisons remain accessible.
- **Generated PDF Reports:** Stored privately in `REPORTS_DIR` until deleted by the user (deleting a report removes the PDF file and metadata without deleting underlying income/deduction records).
- **AI Conversations:** Retained until deleted by the user. Deleting a conversation cascades to its messages.
- **Account Deletion:** Database foreign keys use `ON DELETE CASCADE` so removing a user account purges owned income, deduction, calculation, chat, and report metadata rows. *(Note: self-service account deletion UI + automatic purge of matching PDF files from disk and backup-expiry timeline should be finalized before public launch.)*
- **Backups:** Encrypted database backups rotate on an operator-defined retention window (e.g., 14–30 days) and are never exposed publicly.

---

## 6. Terms of Use (Draft)

- **Permitted Use:** Personal, lawful tax-planning and educational use only. Users must provide accurate information and protect their account credentials.
- **Prohibited Use:** Attempting unauthorized access to other users' records, automated scraping/abuse, uploading malicious files (when uploads are enabled), or submitting fraudulent/misleading tax claims.
- **No Warranty / Limitation of Liability:** Provided "as is" for informational estimation without warranties of uninterrupted availability or legal/financial suitability. Final liability for tax filings remains with the taxpayer.
- **Changes to Rules & Service:** Tax rules change yearly via Finance Acts and notifications. Users must check the displayed Financial Year and Rules Version (`FY2025-26-FA2025-v1.0`) before relying on any output.
- **Governing Law & Contact:** *(To be filled in by legal counsel prior to public launch — jurisdiction, support email, and grievance escalation channel.)*
