# CareTrace

> [!WARNING]
> This repository includes only the features from the first version of a private client project that both parties agreed to make public.
> All personal information and original prompts used in the app have been replaced with sample data templates, so further tuning is required before use.

[한국어](README.md)

## 1. Overview

CareTrace is an Electron app that turns a childcare teacher’s notes into family updates, classroom journals and individual observation reports. The React interface and FastAPI backend show how records are linked, reviewed and exported to Hangul (HWPX).

For the project background, data model and document generation workflow, see the [CareTrace portfolio (PDF, in Korean)](assets/CareTrace.pdf).

## 2. Motivation

CareTrace began with a proposal I emailed to several childcare centers. I wanted to become an AI transformation (AX) engineer who helps people improve their own workflows even if they have little experience with AI. I was especially interested in systems that could observe how people work, identify recurring problems and improve over time.

I studied ontologies to model the relationships between people, activities and records. I also explored retrieval-augmented generation (RAG) to bring relevant records into an AI response. Building examples taught me how to check the results, but working with curated data gave me little practice in spotting real-world exceptions or deciding which techniques would help.

Childcare stood out because teachers have to complete several kinds of paperwork alongside caring for children. I proposed automating that paperwork with AI, and a center that replied hired me to develop CareTrace. Through on-site observation and teacher interviews, I learned that even teachers who already used AI still had to describe the same activity for each document, review drafts and copy the text into the center’s forms.

## 3. Three problems and solutions

| Problem | Solution |
| --- | --- |
| A child’s history was lost between documents. | Store activities and observations by child, then link each interpretation to the scenes that support it. |
| Invented activity tags and invalid curriculum codes were hard to spot. | Remove unrecognized tags, check curriculum codes and retry a daily journal once if validation fails. Teachers can review remaining warnings. |
| Copying drafts into Hangul forms meant retyping the same information. | Assemble document fields into HWPX files. If saved and current class details differ, the teacher chooses which values to keep. |

## 4. Key features

### 4.1 Daily notes and childcare logs from one memo

Teachers describe the day in their own words. The app creates a class note, a personal note about each child’s day, and a childcare log in one go.

https://github.com/user-attachments/assets/9bf0ae7c-c116-4bcc-bec9-53955738e1d7

### 4.2 Observation journals and Hangul documents from a month of notes

Each story becomes part of the child’s record. Choose a moment to write an observation and interpret it by developmental domain, then export it as a Hangul file (HWPX).

https://github.com/user-attachments/assets/6bb6ae1e-3103-416e-85a2-d9e03de47b96

### 4.3 Correct related documents with one request

Tell the chat what went wrong, such as a misspelled name. The app finds every document about the event, previews the changes, and applies them all at once.

https://github.com/user-attachments/assets/c9cf3472-19ae-4454-bd8d-063fb3df3db8

### 4.4 Create a new document tab in chat

When you need a new document, such as a contest entry, ask the app to create a tab and fill it with details from your saved records.

https://github.com/user-attachments/assets/84f0ceb5-90fa-485c-b114-9fae3a0b6238

## 5. Expected impact

Teachers can trace an interpretation back to what they observed. Less time spent retyping and formatting leaves more time to review each child’s record.

## 6. Public edition

This repository is a portfolio reference. It omits real user and center data, conversations, photos, experiments, evaluation and revision history, and distribution tools. Input fields and sample rules stand in for private prompts. Local sample responses replace live model calls. HWPX exports use a new paragraph layout with fictional text and field descriptions. They exclude original free text and photos.

**Use fictional data only.** The app stores inputs and edits locally. With Node.js 22.12+ and uv installed, run these commands from the repository root.

```sh
npm ci
npm run setup
npm start
```

Create a class and a fictional child, then use the child’s short name in a family update memo. Generate records on two separate days in the same month to try the observation report.
