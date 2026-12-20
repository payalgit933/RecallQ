# RecallQ — AI-Powered Digital Memory & Intelligent File Retrieval System

**Project Type:** MCA Mini Project  
**Project Status:** Functional Core Implemented (Active Development)  
**Team Size:** 3 Members  
**Project Repository:** [RecallQ on GitHub](https://github.com/payalgit933/RecallQ)  

---

## ⚡ Quick Start & Setup Instructions

### 1. Prerequisites
- Python 3.14.3 (current development environment)
- PostgreSQL 19
- Git
- Windows PowerShell
- Visual Studio Code

### 2. Environment Activation & Dependencies
```powershell
# Navigate to the project root directory
cd RecallQ-Team

# Activate the backend virtual environment
.\backend\.venv\Scripts\Activate.ps1

# Install project dependencies
python -m pip install -r backend\requirements.txt
```

If PowerShell blocks script activation, use the Python executable in the virtual environment directly:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 3. Database Configuration
Create a PostgreSQL database and user, then configure the database connection in `backend\.env`.

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=recallq_db
DB_USER=recallq_user
DB_PASSWORD=your_database_password
```

Use your own database password. Never commit `.env` to GitHub. The database schema must be initialized before running the application.

### 4. Run the RecallQ Application
From the project root:

```powershell
python backend\app.py
```

Open your browser and visit:
* **Landing Page:** [http://127.0.0.1:5000/](http://127.0.0.1:5000/)
* **Workspace:** [http://127.0.0.1:5000/workspace](http://127.0.0.1:5000/workspace)

---

## 📚 Project Documentation
- [RecallQ GitHub Repository](https://github.com/payalgit933/RecallQ) — Source code, project updates, and collaboration.
- This README — Project overview, setup instructions, architecture, team responsibilities, development workflow, and current implementation status.

---

## 1. Project Overview

RecallQ is an AI-powered digital memory and intelligent file retrieval system designed to help users find information stored across their documents and images without remembering the exact filename or folder location.

Users often store important information in PDFs, Word documents, text files, notes, and images. Finding a particular piece of information later can be difficult when many files have similar names or when the user remembers only a small part of the content.

RecallQ addresses this problem by processing uploaded files, extracting their readable content, and creating searchable document memory. Users can search using remembered words or phrases and receive relevant results with matching text excerpts.

RecallQ is an intelligent retrieval platform, not a permanent file-storage service or cloud drive. Its purpose is to remember and retrieve information extracted from users' files.

**Example:**

A user remembers that an Infosys eligibility document mentioned a minimum of 60% marks but cannot remember its filename.

Instead of manually opening multiple files, the user can search:

> Find the Infosys eligibility document that mentions 60% marks.

RecallQ searches its indexed content, displays relevant results, and shows the text that helped identify each document.

---

## 2. Problem Statement

As the number of digital documents and images increases, users often struggle to locate specific information stored across multiple files and folders.

Traditional file search commonly depends on filenames, folder locations, or exact keywords. This makes it difficult to find information when users remember the content but not the document name or where it was saved.

Therefore, a system is needed that can process different file formats, search their extracted content, rank relevant passages, and explain why a particular document matches the user's query.

---

## 3. Project Objectives

* Develop a clean, responsive interface for searching personal documents and images.
* Allow users to upload supported document files (PDF, DOCX, TXT) and images (PNG, JPG, JPEG).
* Extract readable text from documents and apply **Optical Character Recognition (OCR)** to supported images.
* Prevent duplicate uploads using cryptographic **SHA-256** file hashes.
* Organize searchable content through document and image categories, filters, and timeline views.
* Search indexed document content using keywords and natural-language queries.
* Divide extracted content into smaller passages (chunks) for more focused retrieval.
* Rank matching content using **TF-IDF**, cosine similarity, and keyword matching.
* Display relevant text excerpts and explain why a result matched.
* Store extracted text, chunks, metadata, and search history in PostgreSQL.
* Provide document preview and deletion functionality.
* Protect privacy by deleting original PDF, DOCX, and TXT uploads after successful processing while retaining searchable extracted information.
* Keep indexed memory available when a user leaves the website, closes the browser, or logs out; data remains until the user deletes it.

---

## 4. Proposed Features

### Phase 1 — Core Search and Retrieval (Implemented)

* Search indexed document content using keywords and natural-language queries.
* Rank relevant document passages.
* Display matching document information and text excerpts.
* Show relevance information and reasons for matching.
* Maintain searchable document memory in the database.

### Phase 2 — Document and Image Processing (Implemented)

* Upload PDF, DOCX, and TXT files.
* Extract text from supported document formats.
* Upload supported image formats.
* Apply OCR to extract readable text from images.
* Divide extracted content into searchable chunks.
* Handle unsupported files and extraction errors.

### Phase 3 — Database Integration (Implemented)

* Store document metadata and extracted text in PostgreSQL.
* Store document chunks separately for retrieval.
* Retrieve document information during searches.
* Prevent duplicate uploads using SHA-256 hashes.
* Maintain search history.
* Allow users to preview and delete indexed documents.

### Phase 4 — Relevance-Based Search (Implemented)

* Represent document passages using TF-IDF numerical features.
* Compare search queries with indexed passages using cosine similarity.
* Combine similarity scoring with keyword matching.
* Rank relevant results.
* Display matching excerpts and relevance explanations.

Neural embeddings and advanced semantic retrieval are possible future enhancements. The current search implementation uses TF-IDF, cosine similarity, and keyword matching; it should not be described as a neural-embedding search system.

### Phase 5 — Frontend and Application Integration (Implemented / Improving)

* Build the user interface using HTML, CSS, and vanilla JavaScript.
* Provide a landing page and a searchable workspace.
* Add file upload and document category filters.
* Display search results and matching excerpts.
* Provide document previews, search history, uploaded-file views, and timeline information.
* Connect the interface to the Flask backend through application routes and APIs.
* Improve responsive behaviour, loading states, and overall performance.

---

## 5. Technology Stack

| Component               | Technology                                      | Purpose                                         |
| ----------------------- | ----------------------------------------------- | ----------------------------------------------- |
| Frontend                | HTML5                                           | Page structure                                  |
| Styling                 | CSS3                                            | Responsive layout and visual design             |
| Frontend behaviour      | Vanilla JavaScript                              | Upload, search, filtering, and dynamic updates  |
| Backend                 | Python with Flask                               | Application logic and backend routes            |
| Database                | PostgreSQL 19                                   | Persistent document, chunk, and history storage |
| Database driver         | psycopg2-binary                                 | Python-to-PostgreSQL connectivity                |
| Environment configuration | python-dotenv                                | Load database settings from environment files    |
| Document processing     | Python libraries                                | Extract text from supported documents           |
| PDF processing          | PyMuPDF                                         | Read PDF content                                |
| DOCX processing         | python-docx                                     | Read Word document content                      |
| Image text extraction   | OCR                                             | Extract readable text from supported images     |
| Search and ranking      | TF-IDF, cosine similarity, keyword matching     | Retrieve and rank relevant content              |
| Duplicate detection     | SHA-256                                         | Identify duplicate file content                 |
| Version control         | Git                                             | Track code changes                              |
| Code hosting            | GitHub                                          | Store and collaborate on project code           |
| Development environment | Visual Studio Code                              | Write, run, and debug the application            |

The installed package versions are maintained in `backend/requirements.txt`.

---

## 6. System Workflow

The current workflow is:

1. The user opens RecallQ and enters the workspace.
2. The user uploads supported documents or images.
3. The backend validates the uploaded files.
4. The system calculates a SHA-256 hash to check for duplicate content.
5. The file-processing module extracts text from documents and applies OCR to supported images.
6. Extracted text is divided into smaller searchable chunks.
7. Document information, extracted text, chunks, and metadata are stored in PostgreSQL.
8. After successful processing, original PDF, DOCX, and TXT uploads are deleted. Image originals are currently retained for image previews.
9. The user enters a search query.
10. The search module compares the query with indexed content using TF-IDF, cosine similarity, and keyword matching.
11. The system ranks relevant results and prepares matching excerpts.
12. The workspace displays the results and available document information.
13. The user can preview or delete an indexed document and manage search history.

**System architecture:**

```
User
  |
  v
HTML / CSS / JavaScript Frontend
  |
  | HTTP Requests
  v
Python Flask Backend
  |
  +---- File Upload and Validation
  |
  +---- Document Text Extraction
  |
  +---- Image OCR
  |
  +---- Text Chunking
  |
  +---- Search and Ranking Module
  |       |
  |       +---- TF-IDF
  |       +---- Cosine Similarity
  |       +---- Keyword Matching
  |
  +---- Document and Search History Operations
  |
  v
PostgreSQL Database
  |
  v
Ranked Results and Matching Excerpts
  |
  v
RecallQ Workspace
```

---

## 7. Project Folder Structure

The application is organized into backend, frontend template, styling, and JavaScript components.

```
RecallQ-Team/
|
|-- backend/
|   |-- app.py
|   |-- requirements.txt
|   |-- .env
|   |
|   |-- database/
|   |   |-- connection.py
|   |   |-- storage.py
|   |   `-- __init__.py
|   |
|   |-- services/
|   |   |-- chunker.py
|   |   |-- extractor.py
|   |   |-- privacy.py
|   |   |-- search_engine.py
|   |   `-- __init__.py
|   |
|   |-- templates/
|   |   |-- base.html
|   |   |-- landing.html
|   |   |-- workspace.html
|   |   `-- document_preview.html
|   |
|   |-- static/
|   |   |-- css/
|   |   |   |-- intro.css
|   |   |   |-- landing.css
|   |   |   |-- style.css
|   |   |   `-- workspace.css
|   |   |
|   |   `-- js/
|   |       |-- intro.js
|   |       |-- landing-preview.js
|   |       |-- script.js
|   |       `-- workspace.js
|   |
|   `-- uploads/
|
|-- .gitignore
`-- README.md
```

* `backend/`: Flask application and backend dependencies.
* `backend/database/`: PostgreSQL connection and document storage operations.
* `backend/services/`: Text extraction, chunking, privacy-related processing, and search logic.
* `backend/templates/`: HTML templates for the landing page, workspace, and document preview.
* `backend/static/css/`: Stylesheets for the application interface.
* `backend/static/js/`: JavaScript for frontend interactions.
* `backend/uploads/`: Local working directory for uploaded files retained during processing and supported image previews.
* `.gitignore`: Prevent local configuration, secrets, virtual environments, and other excluded files from being committed.

The `.env` file is local configuration and must not be committed. Use an example configuration file when sharing setup instructions.

---

## 8. Team Members and Responsibilities

The team has three members. Each member owns a major area while coordinating with the other members.

### Member 1 — Payal Kumari: Backend and Integration

**Primary responsibility:** Backend development and application integration.

Tasks:

* Develop and maintain Flask backend functionality.
* Work on application routes and backend integration.
* Coordinate frontend-backend communication.
* Help test application workflows and resolve integration issues.
* Review code changes and coordinate team development.

### Member 2 — Nitish Kumar Yadav: Frontend Developer

**Primary responsibility:** Frontend interface and user experience.

Tasks:

* Develop the landing page and workspace interface.
* Build the search interface and upload interactions.
* Create responsive layouts using HTML and CSS.
* Implement frontend behaviour using vanilla JavaScript.
* Display search results, matching excerpts, uploaded files, and timeline information.
* Improve loading, empty-result, and error states.
* Integrate frontend components with Flask routes.

### Member 3 — Rahematullah: File Processing and Database

**Primary responsibility:** Document processing and database-related development.

Tasks:

* Work on supported document and image processing.
* Implement or maintain text extraction and OCR workflows.
* Work on text chunking and indexed content.
* Design and maintain PostgreSQL data storage.
* Coordinate database operations with the backend.
* Help test file processing and retrieval workflows.

**Team rule:** Responsibilities identify ownership, not isolation. All members should understand the overall workflow, review one another's work, and help test the complete application.

---

## 9. Git and GitHub Collaboration Workflow

We use Git branches so team members can work independently and review changes before they are merged into the shared project.

### Main branches

* `main`: Shared, integrated project code.
* `Nitish_Yadav`: Nitish's working branch.
* Other team members should use their agreed individual working branches.

Each member should normally work on their own branch. Additional feature branches can be created when necessary.

### Step 1 — Clone the repository

Each teammate should accept the GitHub collaborator invitation, install Git, configure their Git identity, and clone the repository.

```
git clone https://github.com/payalgit933/RecallQ.git
cd RecallQ
```

Open the cloned project folder in VS Code.

### Step 2 — Switch to your working branch

For Nitish:

```
git switch Nitish_Yadav
git pull origin Nitish_Yadav
```

For another team member, switch to the branch assigned to them:

```
git switch your-branch-name
git pull origin your-branch-name
```

Replace `your-branch-name` with the actual branch name. If the branch does not exist locally, it may need to be checked out from the remote repository.

### Step 3 — Make and commit changes

After making a small, focused change, check its status:

```
git status
```

Stage and commit the relevant files:

```
git add .
git commit -m "Describe your changes"
```

Use a clear commit message that describes the change.

### Step 4 — Push your branch

For Nitish:

```
git push origin Nitish_Yadav
```

For another team member:

```
git push origin your-branch-name
```

The first push of a new local branch may use `git push -u origin your-branch-name` to set its upstream branch.

### Step 5 — Create a pull request

On GitHub:

1. Open the RecallQ repository.
2. Select Pull requests.
3. Click New pull request.
4. Select the intended base branch and compare branch.
5. Review the changes and create the pull request.
6. Ask another team member to review it.
7. Merge the pull request after the changes are approved and tested.

The target branch should be agreed by the team before creating the pull request. Do not assume that every working branch should be merged directly into `main`.

### Step 6 — Update your working branch

Before starting a new task, update your local branch carefully and coordinate with the team if shared changes have been merged.

### Important Git rules

* Check the current branch using `git branch` before making changes.
* Save your work before switching branches.
* Commit only the changes you intend to include.
* Do not commit `.env` files, database passwords, virtual environments, or uploaded user documents.
* Avoid having multiple people edit the same files unnecessarily.
* Review pull requests before merging.
* Do not force-push shared branches.
* If a merge conflict occurs, discuss it with the team before resolving it.
* Do not merge unfinished or untested features into the shared branch.

---

## 10. Development Roadmap

The project is being developed in small, testable milestones.

| Milestone | Work                              | Completion criteria                                                |
| --------- | --------------------------------- | ------------------------------------------------------------------ |
| 1         | Project planning and Git setup    | Shared repository, README, and team workflow                        |
| 2         | Application interface             | Landing page and workspace available                               |
| 3         | Backend and database foundation   | Flask application connected to PostgreSQL                          |
| 4         | File upload and validation        | Supported documents and images can be uploaded                     |
| 5         | Document and image processing     | Text extraction, OCR, and chunking work                             |
| 6         | Search and retrieval              | Indexed content can be searched and ranked                         |
| 7         | Result presentation               | Matching excerpts and relevance explanations are displayed         |
| 8         | Memory management                 | Preview, deletion, uploaded-file views, and search history work     |
| 9         | Testing and performance           | Main workflows, edge cases, and larger libraries are tested        |
| 10        | Documentation and presentation    | Final report, screenshots, workflow diagram, and demo are prepared |

The milestones may be adjusted based on progress and project deadlines. Advanced semantic retrieval, deployment, authentication, and other enhancements may be considered as future work.

---

## 11. Current MVP Scope

The current functional core of RecallQ includes:

* A landing page and searchable workspace.
* Upload support for PDF, DOCX, TXT, PNG, JPG, and JPEG files.
* Text extraction from supported document formats.
* OCR-based text extraction from supported images.
* Text chunking and persistent indexed content.
* PostgreSQL storage for document information and chunks.
* SHA-256 duplicate detection.
* TF-IDF and cosine-similarity-based retrieval with keyword matching.
* Ranked search results with matching excerpts and relevance information.
* Document preview and deletion.
* Uploaded-file listing and timeline interface.
* Search history with a clear-history option.

The current MVP focuses on reliable information retrieval. It is not intended to act as a permanent file-storage drive. Original PDF, DOCX, and TXT uploads are deleted after successful processing, while extracted searchable memory is retained. Image originals are currently retained to support image previews.

---

## 12. Testing Plan

The application should be tested using realistic documents, images, and search queries.

| Test case                            | Expected behaviour                                                    |
| ------------------------------------ | --------------------------------------------------------------------- |
| Upload a supported PDF               | Text is extracted and indexed                                          |
| Upload a supported DOCX              | Document text is extracted and indexed                                 |
| Upload a supported TXT               | Text is extracted and indexed                                          |
| Upload a supported image             | OCR is attempted and extracted text is indexed when available         |
| Upload duplicate file content        | SHA-256 duplicate detection prevents redundant processing             |
| Search for an existing word          | Relevant indexed documents are displayed                              |
| Search with different letter cases   | Matching is not dependent on letter case                               |
| Search for a phrase                  | Relevant passages are returned where the content matches              |
| Search for an absent word            | A clear no-results message appears                                     |
| Search an empty query                | The system handles the empty query safely                              |
| Upload an unsupported file           | The system displays an appropriate error                               |
| Preview an indexed document          | The document preview or available extracted content is displayed      |
| Delete an indexed document           | Its database record and associated chunks are removed                 |
| Open search history                  | Previously saved searches are displayed                               |
| Clear search history                 | Search history is removed after the user requests it                   |
| Restart the application              | Persisted document memory remains available                            |

Testing should be repeated after significant backend, database, or frontend changes.

---

## 13. Security and Privacy Considerations

RecallQ processes personal documents and images, so file handling and privacy are important.

* Validate file types and sizes before processing.
* Use parameterized SQL queries for database operations.
* Keep database credentials and secrets in environment variables.
* Never commit `.env` files, passwords, or private documents to GitHub.
* Keep local upload data out of the public repository.
* Handle malformed files and extraction failures safely.
* Restrict access to uploaded files and prevent unsafe file paths.
* Use test documents during development.
* Delete original PDF, DOCX, and TXT uploads after successful processing.
* Retain extracted text, chunks, metadata, and search indexes so users can search their information later.
* Do not delete searchable memory merely because a user logs out, closes the browser, or leaves the website.
* Keep search history until the user chooses to clear it.
* Provide document deletion so users can remove indexed information they no longer want.
* Before multi-user deployment, implement authentication, authorization, and strict user-level data isolation.
* Explain data retention and backup policies before production deployment.

The current implementation is a development project. Production deployment requires additional security review, access controls, and privacy testing.

---

## 14. Expected Outcome

The expected outcome is a working web application that helps users retrieve personal information by searching the content of their documents and images instead of relying only on filenames or folder locations.

RecallQ processes uploaded files, stores searchable extracted information, ranks relevant passages, and presents matching excerpts to the user. The project demonstrates practical implementation of web development, Python, Flask, PostgreSQL, document processing, OCR, information retrieval, and GitHub collaboration.

---

## 15. Current Project Status

* [x] GitHub repository created.
* [x] Team collaboration and working-branch workflow established.
* [x] Landing page and workspace interface developed.
* [x] Frontend implemented using HTML, CSS, and vanilla JavaScript.
* [x] Flask backend integrated with the frontend.
* [x] PostgreSQL database configured.
* [x] Document metadata and extracted content stored in PostgreSQL.
* [x] Document chunks stored and retrieved from the database.
* [x] PDF, DOCX, and TXT text extraction implemented.
* [x] Supported image upload and OCR processing implemented.
* [x] SHA-256 duplicate detection implemented.
* [x] TF-IDF, cosine similarity, and keyword-based search implemented.
* [x] Ranked search results and matching excerpts implemented.
* [x] Document preview functionality implemented.
* [x] Document deletion functionality implemented.
* [x] Search history retrieval and clearing implemented.
* [x] Uploaded-file listing and timeline interface implemented.
* [x] Privacy handling for original PDF, DOCX, and TXT uploads implemented.
* [ ] Initial workspace loading and large-library performance improvements.
* [ ] Complete end-to-end testing across different browsers and file collections.
* [ ] Production deployment and multi-user security review.
* [ ] Final project report, screenshots, and presentation preparation.

*The checklist reflects the current development status and should be updated as implementation and testing progress.*

---

## 16. Conclusion

RecallQ aims to make personal information retrieval easier by helping users search for what they remember instead of relying on filenames or folder locations.

The project combines document processing, OCR, database storage, and relevance-based search in a web application. The team will continue developing the system incrementally, testing each major workflow, improving performance and privacy, and documenting the implementation as the project evolves.


