# CareTrace

[한국어](README.md)

## 1. Overview

CareTrace is an Electron app that turns a childcare teacher’s notes into family updates, classroom journals and individual observation reports. The React interface and FastAPI backend show how records are linked, reviewed and exported to Hangul (HWPX).

## 2. Motivation

Teachers described the same activity several times for different readers. Even with AI drafts, they still had to explain earlier events, check details and move text into the center’s forms.

## 3. Three problems and solutions

| Problem | Solution |
| --- | --- |
| A child’s history was lost between documents. | Store activities and observations by child, then link each interpretation to the scenes that support it. |
| Invented activity tags and invalid curriculum codes were hard to spot. | Remove unrecognized tags, check curriculum codes and retry a daily journal once if validation fails. Teachers can review remaining warnings. |
| Copying drafts into Hangul forms meant retyping the same information. | Assemble document fields into HWPX files. If saved and current class details differ, the teacher chooses which values to keep. |

## 4. Expected impact

Teachers can trace an interpretation back to what they observed. Less time spent retyping and formatting leaves more time to review each child’s record.

## 5. Public edition

This repository is a portfolio reference. It omits real user and center data, conversations, photos, experiments, evaluation and revision history, and distribution tools. Input fields and sample rules stand in for private prompts. Local sample responses replace live model calls. HWPX exports use a new paragraph layout with fictional text and field descriptions. They exclude original free text and photos.

**Use fictional data only.** The app stores inputs and edits locally. With Node.js 22.12+ and uv installed, run these commands from the repository root.

```sh
npm ci
npm run setup
npm start
```

Create a class and a fictional child, then use the child’s short name in a family update memo. Generate records on two separate days in the same month to try the observation report.
