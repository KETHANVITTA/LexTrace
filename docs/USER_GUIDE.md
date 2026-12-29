# User guide

## Getting started
Create an account on the sign-in page. The very first account on a new installation is the administrator. Everyone else starts as a
**client**: you can upload documents and ask about them, and you see only your own documents. An administrator can change your role.

## Upload a document
Choose **Upload PDF or DOCX** (up to 50 MB). Scanned PDFs are read with OCR. The document appears on the left. While it says *Reading…* you can't
ask about it yet; if it says *Couldn't be read*, select it to see why.

## Ask a question
Select the document and type a question under **Ask**. Each answer shows:

- numbered citations. Select one to see the exact passage, its page and section;
- a line saying the answer was checked against the document, with a confidence score;
- other passages that were considered, collapsed underneath.

**If you see "Check this answer before relying on it"**, part of the answer could not be verified: a figure, a quote or a citation isn't in the document.
The warning lists what failed. Read the cited passage yourself.

**If the app says it couldn't find anything**, the document doesn't appear to address your question. Rephrase using the document's own words
(for example "terminate" rather than "end the deal"), or the document may simply not cover it.

**If your question is blocked** as an attempt to change how the assistant works, it wasn't sent. Ask about the document's content instead.
Repeated attempts are reported to administrators.

Rate answers with **Helpful / Partly helpful / Not helpful**. Add a note when it wasn't right: this is how the team finds weak spots.

## Summary
Under **Summary**, choose **Summarize this document** for a plain-English summary, a table of obligations (who must do what, and what happens if they don't),
and a list of clauses that need attention (uncapped liability, automatic renewal, non-compete, and similar). Items marked *Quote not found in the document*
could not be matched to the text, so check them. Pattern matches are prompts to look closer, not legal conclusions.

## Compare versions
Upload both versions, choose **Compare versions**, pick the original and the revised one. You get a short summary, a list of key changes
(changed periods and amounts are spelled out, e.g. *thirty (30) days → forty-five (45) days*), and the clauses side by side with changed words highlighted.
Clauses marked **Review closely** touch risky topics. Unchanged clauses are hidden until you ask for them.

## Sharing (lawyers and administrators)
Open a document you own and choose **Share**. Enter the email of a lawyer, paralegal, viewer or administrator to give them read access. Clients can't
be given access to other people's documents.

## Roles
| Role | Can do |
|---|---|
| Lawyer | Upload, ask, delete own, share, download |
| Paralegal | Ask about and download documents shared with them |
| Client | Upload and ask about their own documents |
| Viewer | Ask about shared documents; amounts, personal data and counterparty names are hidden; no download |
| Admin | Everything, plus the dashboard, audit log and role changes. Every time an admin opens someone else's document it is logged |

## Dashboard (admins)
Questions per day, the share of answers flagged low confidence, questions with nothing relevant found, response times, AI usage, how often answers
were rated helpful, and injection attempts blocked.

## Limits
100 requests per hour per person. The tool can miss a paraphrase that changes meaning ("may" vs "must"), so confidence is a guide, not a guarantee.
It does not give legal advice.
