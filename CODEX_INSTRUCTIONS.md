# RecruitAI — Frontend Development Specification

## 1. Project Overview

Build a complete, modern, responsive frontend for **RecruitAI**, a local-first multilingual AI recruitment assistant.

RecruitAI helps recruitment teams:
- Manage candidate records imported from Excel.
- Explore and search available job openings.
- Interact with an AI recruitment assistant.
- Conduct conversations in English, Telugu and Hindi.
- Eventually communicate with candidates through browser voice and mobile telephony.

The current implementation supports candidate management, job knowledge base APIs and text-based AI conversations.

Do not pretend that future features are already implemented.

## 2. Technology Stack

- React with Vite.
- JavaScript and JSX.
- CSS for styling.
- FastAPI backend.
- SQLite database.
- Ollama running locally.
- AI model: `gemma3:4b`.

Use free dependencies only. Do not introduce paid services, API keys or cloud dependencies.

Use reusable React components and maintain a clean project structure.

## 3. Design Direction

Create a premium enterprise SaaS dashboard.

### Theme

Light theme with:
- Dark navy sidebar.
- White content surfaces.
- Very light grey page background.
- Blue and violet accent colours.
- Subtle borders and shadows.
- Rounded cards and buttons.
- Modern typography.
- Clear spacing and visual hierarchy.

Suggested colours:
- Sidebar: #111827
- Primary: #5B5CE2
- Secondary: #7778F5
- Background: #F5F7FB
- Surface: #FFFFFF
- Main text: #172033
- Muted text: #778197
- Success: #16A36A
- Warning: #E9A23B
- Error: #DC5353

Use DM Sans or a similar clean font.

### Design quality

The interface should look like a professionally designed recruitment SaaS product, not a basic student project.

Include:
- Responsive sidebar.
- Consistent navigation.
- Professional icons.
- Loading states.
- Empty states.
- Error messages.
- Success notifications.
- Confirmation dialogs where appropriate.
- Accessible form labels and controls.
- Responsive layouts for smaller screens.

Avoid excessive gradients, unnecessary animations and emoji-based navigation icons.

## 4. Application Layout

Create a persistent application shell with:

### Sidebar

Brand: RecruitAI

Navigation:
1. Overview
2. Candidates
3. Job Openings
4. AI Playground
5. Settings

At the bottom:
- Local AI Engine status.
- Ollama connection status.

The sidebar should support a collapsed state on smaller screens.

### Top Header

Include:
- Current page title.
- Breadcrumb or short page description.
- Backend connection indicator.
- AI model status.
- Profile/avatar placeholder.

Do not display fabricated user identity or connection status.

## 5. Overview Dashboard

Display:

### Statistics
- Total Candidates.
- Available Jobs.
- Candidates with Contact Consent.
- Candidates Pending.

Use actual backend data wherever available.

Do not invent conversation counts, interested candidates or follow-up statistics. These can be shown as clearly marked future capabilities or omitted.

### Quick Actions
- Import Candidates.
- Browse Job Openings.
- Start AI Conversation.

### Recent Candidates
Display a small table of recently added candidates using actual API data.

### AI Engine Status
Show:
- Backend connectivity.
- Ollama connectivity.
- Configured model.
- Model availability.

Use the existing `/health` endpoint.

## 6. Candidate Management

Create a complete candidate management page.

### Candidate Table

API:
`GET /api/candidates`

Display:
- Candidate ID.
- Candidate Name.
- Phone Number.
- Email.
- Position.
- Experience.
- Preferred Language.
- Contact Consent.
- Status.

Include:
- Search.
- Filters.
- Sorting.
- Pagination.
- Loading and empty states.

### Excel Import

Support `.xlsx` uploads.

Use the existing APIs:

`POST /api/candidates/preview`

`POST /api/candidates/upload`

Workflow:

1. User selects an Excel file.
2. Display selected filename and file size.
3. Upload it to the preview endpoint.
4. Show validation summary.
5. Display valid and invalid rows.
6. Show row-level validation errors.
7. Allow importing only when validation succeeds.
8. Ask for confirmation before final import.
9. Call the upload endpoint.
10. Display import results.
11. Refresh the candidate table.

Do not directly insert candidates from the frontend.

The backend is responsible for validation and database insertion.

Important: Candidates without contact consent may exist in the database. Display their consent status clearly. Never imply they are eligible for outreach.

## 7. Job Openings

Create a professional job listing page.

APIs:

`GET /api/jobs`

`GET /api/jobs/search?q=Python`

`GET /api/jobs/{job_id}`

Features:
- Search jobs by title and keywords.
- Job cards or a clean listing table.
- Job ID.
- Job title.
- Category.
- Experience requirements.
- Required skills.
- Location when available.
- Employment type when available.
- View Details action.

Clicking a job should open a detailed view with:
- Job description.
- Responsibilities.
- Required skills.
- Preferred skills.
- Experience.
- Education.
- Additional information.

Do not invent missing job details.

The current job descriptions are generic demonstration data, not confirmed company vacancies. Make this clear in the interface.

## 8. AI Playground

This is a key feature of RecruitAI.

Create a professional chat workspace.

### Layout

Left panel:
- Select a job opening.
- Select conversation language.
- Start a new conversation.
- Display current job context.

Main panel:
- Chat messages.
- User and AI message styling.
- Message input.
- Send button.
- Loading indicator.
- Conversation history within the current browser session.

### Supported Languages

- English — primary.
- Telugu.
- Hindi.

English should be the default.

Allow the user to switch languages during a conversation.

### Backend API

`POST /api/ai/chat`

Request format:

```json
{
  "job_id": "JOB001",
  "candidate_message": "Could you explain this job?",
  "language": "English",
  "conversation_history": []
}
```

Use the actual selected job ID and language.

Maintain conversation history in React state and send previous messages with subsequent requests.

Display the response returned by the backend.

Handle:
- Invalid job ID.
- Empty message.
- Backend unavailable.
- AI timeout.
- Unexpected errors.

Do not generate fake AI responses in the frontend.

### Chat Experience

Include:
- Suggested starter questions.
- Auto-scroll to latest message.
- Enter to send.
- Shift + Enter for a new line.
- Clear conversation action with confirmation.
- Distinct loading state while Gemma generates a response.

## 9. Settings

Create a basic settings page containing:

- Backend URL: `http://localhost:8000`
- Ollama URL: `http://localhost:11434`
- AI model: `gemma3:4b`
- Supported languages.
- Backend connection status.
- Ollama connection status.

These should initially be informational settings. Do not implement configuration changes that the backend does not support.

## 10. Future Voice Features

Prepare the application structure for a future Voice Studio module.

The eventual experience should support:
- Browser microphone input.
- Speech-to-text.
- AI-generated responses.
- Text-to-speech.
- English, Telugu and Hindi.
- Language switching.
- Live conversation transcripts.

However, do not implement fake microphone functionality or simulated voice calls.

The current milestone is a text-based AI playground.

Browser voice functionality will be implemented in a separate milestone.

Real mobile telephony will also be a separate future milestone.

## 11. API Integration

Backend base URL:

`http://localhost:8000`

Existing endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Backend welcome/status |
| GET | `/health` | Backend and Ollama health |
| GET | `/api/candidates` | List candidates |
| POST | `/api/candidates/preview` | Preview Excel |
| POST | `/api/candidates/upload` | Import candidates |
| GET | `/api/jobs` | List jobs |
| GET | `/api/jobs/search?q=` | Search jobs |
| GET | `/api/jobs/{job_id}` | Job details |
| POST | `/api/ai/chat` | AI conversation |

Before implementing API integration, inspect the actual backend source code and response schemas.

Do not assume response structures that are not verified.

Create a centralized API service module instead of scattering fetch calls across components.

Handle network failures and HTTP errors consistently.

## 12. Code Organization

Organize the frontend into reusable modules.

Suggested structure:

```text
frontend/
  src/
    components/
      layout/
      common/
      candidates/
      jobs/
      chat/
    pages/
      Overview.jsx
      Candidates.jsx
      Jobs.jsx
      AIPlayground.jsx
      Settings.jsx
    services/
      api.js
    hooks/
    context/
    utils/
    App.jsx
    App.css
    index.css
    main.jsx
```

Adjust the structure if a better maintainable approach is appropriate.

Avoid putting the entire application into one JSX file.

## 13. Coding Standards

- Use functional React components and hooks.
- Keep components small and reusable.
- Use meaningful variable and function names.
- Avoid unnecessary dependencies.
- Avoid duplicated API logic.
- Keep API configuration centralized.
- Use proper error handling.
- Do not hardcode dynamic candidate or job data.
- Do not expose sensitive candidate data unnecessarily.
- Never store candidate information in browser local storage without a genuine requirement.
- Keep existing backend files untouched.
- Do not change the SQLite schema or backend API contracts.
- Do not introduce paid services.

## 14. Implementation Process

Before coding:

1. Inspect the entire existing repository.
2. Read the FastAPI backend and actual API response formats.
3. Inspect the current Vite frontend.
4. Identify any existing dependencies.
5. Present a short implementation plan.

Then implement the complete frontend.

Do not stop after creating a static mockup.

Connect all currently implemented features to the real backend.

Run the production build:

`npm run build`

Fix all build errors.

Test each page and API integration where possible.

## 15. Acceptance Criteria

The frontend milestone is complete when:

- Application starts using `npm run dev`.
- Application builds successfully using `npm run build`.
- Sidebar navigation works.
- Overview loads real candidate and job statistics.
- Candidate table loads real database records.
- Excel preview and import work.
- Job search and job details work.
- AI Playground communicates with Gemma through FastAPI.
- English, Telugu and Hindi selections work.
- Loading, empty and error states are implemented.
- Responsive layouts work.
- No fake backend data is presented as real data.
- Existing backend functionality remains unchanged.

## Final Instruction

Build RecruitAI as a polished, maintainable, professional recruitment SaaS application.

Prioritize functionality, clean architecture, accurate backend integration and visual consistency.

Do not merely produce a visual prototype. Deliver a working frontend connected to the existing local backend.

If an implementation decision requires backend changes, explain the requirement and ask before changing the backend.
