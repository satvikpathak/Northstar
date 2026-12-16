/* Realistic fixtures for NEXT_PUBLIC_MOCK=1. Dates are relative to today so the demo always looks current. */
import type {
  AgentConfig,
  AgentRun,
  AgentStep,
  ChatMessage,
  Checklist,
  DatasetCandidate,
  Milestone,
  Nudge,
  Paper,
  Project,
  Proposal,
  Review,
  ScopeFields,
  ScopeVersion,
  Submission,
  ToolInfo,
  User,
} from "../types";
import { addDays, parseDate, startOfToday, toISODate } from "../utils";

export const d = (offset: number) => toISODate(addDays(startOfToday(), offset));
export const ts = (offsetDays: number, hour = 10, minute = 0) => {
  const t = addDays(startOfToday(), offsetDays);
  t.setHours(hour, minute, 0, 0);
  return t.toISOString();
};

export const users: (User & { password: string })[] = [
  { id: 1, email: "student@demo.edu", name: "Aisha Verma", role: "student", password: "demo1234" },
  { id: 2, email: "faculty@demo.edu", name: "Dr. Rohan Mehta", role: "faculty", password: "demo1234" },
  { id: 3, email: "admin@demo.edu", name: "Admin", role: "admin", password: "demo1234" },
  { id: 4, email: "kabir@demo.edu", name: "Kabir Singh", role: "student", password: "demo1234" },
  { id: 5, email: "meera@demo.edu", name: "Meera Iyer", role: "student", password: "demo1234" },
];

export const members: Record<number, number[]> = { 1: [1, 4], 2: [1], 3: [1], 4: [5], 5: [4], 6: [5] };

const baseProject = {
  team_size: 2,
  weekly_hours: 10,
  github_url: null,
  checklist_id: 1,
  last_checkin_at: ts(-2, 9),
  created_at: ts(-60),
  updated_at: ts(-1),
};

export const projects: Project[] = [
  {
    ...baseProject,
    id: 1,
    owner_id: 1,
    title: "SignBridge: real-time sign language recognition for classrooms",
    idea: "A webcam app that recognises Indian Sign Language gestures in real time and shows live captions so hearing-impaired students can follow lectures and ask questions.",
    course: "Neural Networks & Deep Learning",
    domain: "Computer vision",
    team_size: 2,
    weekly_hours: 12,
    start_date: d(-56),
    deadline: d(70),
    github_url: "https://github.com/demo-team/signbridge",
    status: "in_progress",
    health: "on_track",
  },
  {
    ...baseProject,
    id: 2,
    owner_id: 1,
    title: "LeafScan: crop disease detection from smartphone photos",
    idea: "Detect common tomato and potato leaf diseases from a phone photo and suggest treatment, working offline on low-end Android devices.",
    course: "Neural Networks & Deep Learning",
    domain: "Agriculture",
    start_date: d(-35),
    deadline: d(48),
    status: "planned",
    health: "at_risk",
  },
  {
    ...baseProject,
    id: 3,
    owner_id: 1,
    title: "DSA Tutor: retrieval-augmented helper for data structures",
    idea: "A chat tutor that answers questions about the course's data structures notes and past assignments, citing the exact slide.",
    course: "Agentic AI Applications",
    domain: "EdTech",
    team_size: 1,
    weekly_hours: 8,
    start_date: d(-4),
    deadline: d(96),
    checklist_id: 2,
    status: "ideation",
    health: "unknown",
    last_checkin_at: null,
  },
  {
    ...baseProject,
    id: 4,
    owner_id: 5,
    title: "FakeShield: multilingual misinformation detector",
    idea: "Classify WhatsApp-style forwards in Hindi and English as likely misleading, with explanations.",
    course: "Neural Networks & Deep Learning",
    domain: "NLP",
    team_size: 3,
    start_date: d(-50),
    deadline: d(20),
    status: "in_progress",
    health: "behind",
  },
  {
    ...baseProject,
    id: 5,
    owner_id: 4,
    title: "GaitGuard: fall detection for elderly care",
    idea: "Accelerometer-based fall detection on a wrist wearable with a phone alert.",
    course: "Neural Networks & Deep Learning",
    domain: "Healthcare",
    start_date: d(-42),
    deadline: d(55),
    status: "in_progress",
    health: "on_track",
  },
  {
    ...baseProject,
    id: 6,
    owner_id: 5,
    title: "TrafficSense: congestion forecasting from CCTV counts",
    idea: "Forecast junction congestion 30 minutes ahead from vehicle counts.",
    course: "Agentic AI Applications",
    domain: "Smart cities",
    start_date: d(-28),
    deadline: d(62),
    status: "scoped",
    health: "at_risk",
  },
];

const scopeV1: ScopeFields = {
  problem_statement:
    "Hearing-impaired students struggle to follow live lectures because interpreters are scarce. We will build a webcam app that recognises 50 common Indian Sign Language (ISL) signs in real time.",
  objectives: [
    "Recognise 50 ISL signs from a laptop webcam",
    "Show captions with under 500 ms delay",
    "Evaluate with 5 signers",
  ],
  in_scope: ["Isolated sign recognition", "Laptop webcam input", "English captions"],
  out_of_scope: ["Continuous sentence translation", "Mobile app"],
  deliverables: ["Trained model", "Demo web app", "Final report"],
  success_metrics: ["Top-1 accuracy >= 80% on held-out signers"],
  risks: [
    { risk: "Too little training data for ISL", likelihood: "high", impact: "high", mitigation: "Use INCLUDE dataset plus own recordings" },
  ],
  feasibility_score: 62,
  feasibility_notes: "Feasible if data is found quickly; 50 signs may be ambitious for 12 hours a week.",
};

const scopeV2: ScopeFields = {
  problem_statement:
    "Hearing-impaired students struggle to follow live lectures because qualified Indian Sign Language (ISL) interpreters are scarce. SignBridge will recognise 40 high-frequency classroom ISL signs from a laptop webcam in real time and show them as live captions, so a student can ask and answer questions without an interpreter.",
  objectives: [
    "Train a pose-based classifier that recognises 40 classroom ISL signs with >= 85% top-1 accuracy on unseen signers by week 10",
    "Run end-to-end at >= 15 FPS on a mid-range laptop CPU with caption latency under 400 ms",
    "Run a usability study with at least 5 deaf or hard-of-hearing participants and report SUS scores",
  ],
  in_scope: [
    "Isolated sign recognition (one sign at a time)",
    "MediaPipe Holistic keypoints as model input",
    "Browser demo with live captions",
    "Evaluation on held-out signers",
  ],
  out_of_scope: [
    "Continuous sentence-level translation",
    "Facial-expression grammar",
    "Native mobile apps",
    "Speech-to-sign generation",
  ],
  deliverables: [
    "Curated 40-sign dataset split with signer-independent test set",
    "Trained model + training notebook",
    "Web demo (React + ONNX runtime)",
    "Usability study report",
    "Final report and viva slides",
  ],
  success_metrics: [
    "Top-1 accuracy >= 85% on held-out signers",
    "Median caption latency < 400 ms",
    "SUS score >= 70 from participants",
  ],
  risks: [
    { risk: "Limited ISL data for some signs", likelihood: "medium", impact: "high", mitigation: "Combine INCLUDE-50 with 10 self-recorded signers; drop signs with < 30 clips" },
    { risk: "Signer variation hurts generalisation", likelihood: "high", impact: "medium", mitigation: "Normalise keypoints, augment with mirroring and speed jitter" },
    { risk: "Recruiting study participants", likelihood: "medium", impact: "medium", mitigation: "Partner with the campus disability cell in week 4" },
    { risk: "Real-time performance on CPU", likelihood: "low", impact: "medium", mitigation: "Use a small GRU on keypoints, not raw video" },
  ],
  feasibility_score: 78,
  feasibility_notes:
    "Feasible for 2 students at 12 h/week. Narrowing to 40 signs and using keypoints instead of raw video removes the main compute risk.",
};

export const scopeVersions: ScopeVersion[] = [
  { ...scopeV1, id: 11, project_id: 1, version: 1, accepted: true, created_by: "agent", created_at: ts(-52) },
  { ...scopeV2, id: 12, project_id: 1, version: 2, accepted: true, created_by: "user", created_at: ts(-45) },
  {
    id: 21,
    project_id: 2,
    version: 1,
    accepted: true,
    created_by: "agent",
    created_at: ts(-30),
    problem_statement:
      "Smallholder farmers lose up to 30% of tomato and potato yield to leaf diseases that are identified too late. LeafScan will classify 10 common diseases from a smartphone leaf photo, offline, on a low-end Android phone.",
    objectives: [
      "Reach >= 90% accuracy on PlantVillage test split and >= 75% on field photos",
      "Run inference in < 1 s on a 3 GB RAM Android phone",
    ],
    in_scope: ["Tomato and potato leaves", "10 disease classes + healthy", "Offline TFLite model"],
    out_of_scope: ["Pest detection", "Soil analysis"],
    deliverables: ["TFLite model", "Android demo app", "Field-photo test set", "Report"],
    success_metrics: ["Field-photo accuracy >= 75%", "p95 latency < 1 s"],
    risks: [
      { risk: "Lab photos do not match field conditions", likelihood: "high", impact: "high", mitigation: "Collect 300 field photos with the agriculture dept" },
    ],
    feasibility_score: 70,
    feasibility_notes: "Achievable; the field test set is the critical risk.",
  },
];

export const proposals: Proposal[] = [
  {
    id: 101,
    project_id: 1,
    run_id: 9,
    kind: "scope",
    title: "Add a signer-independent evaluation protocol and tighten the latency target",
    status: "draft",
    decided_by: null,
    decided_at: null,
    created_at: ts(-1, 15, 20),
    payload: {
      ...scopeV2,
      objectives: [
        ...scopeV2.objectives.slice(0, 2),
        "Run a usability study with at least 6 deaf or hard-of-hearing participants and report SUS scores",
        "Publish a reproducible signer-independent benchmark split for the 40 signs",
      ],
      success_metrics: [
        "Top-1 accuracy >= 85% on held-out signers (5-fold signer-independent CV)",
        "Median caption latency < 300 ms",
        "SUS score >= 70 from participants",
      ],
      risks: [
        ...scopeV2.risks,
        { risk: "Benchmark leakage between signers", likelihood: "low", impact: "high", mitigation: "Split strictly by signer ID and freeze the split in week 5" },
      ],
      feasibility_score: 81,
      feasibility_notes:
        "Still feasible. The new benchmark split costs about 6 hours but makes the evaluation defensible at the viva.",
    },
  },
  {
    id: 102,
    project_id: 1,
    run_id: 10,
    kind: "plan",
    title: "Re-plan after data collection slipped 4 days",
    status: "draft",
    decided_by: null,
    decided_at: null,
    created_at: ts(-1, 16, 5),
    payload: {
      summary:
        "Data collection finished 4 days late. Moving model training and the web demo by 4 days still fits the deadline with 6 days of slack before the report.",
      fits_deadline: true,
      critical_path: ["M1", "M2", "M3", "M5", "M7"],
      milestones: [],
    },
  },
];

function ms(
  id: number,
  project_id: number,
  key: string,
  title: string,
  start: number,
  due: number,
  extra: Partial<Milestone> = {},
): Milestone {
  return {
    id,
    project_id,
    key,
    title,
    description: "",
    deliverables: [],
    depends_on: [],
    effort_hours: 20,
    start_date: d(start),
    due_date: d(due),
    on_critical_path: false,
    slack_days: 0,
    checklist_item_ids: [],
    status: "todo",
    completed_at: null,
    ...extra,
  };
}

export const milestones: Milestone[] = [
  ms(1, 1, "M1", "Literature review & dataset shortlist", -56, -42, {
    description: "Survey ISL recognition work and shortlist datasets with licences.",
    deliverables: ["Related-work summary", "Dataset shortlist"],
    effort_hours: 24,
    on_critical_path: true,
    status: "done",
    completed_at: ts(-42),
    checklist_item_ids: ["lit-review"],
  }),
  ms(2, 1, "M2", "Data collection & keypoint pipeline", -41, -20, {
    description: "Record 10 signers, extract MediaPipe keypoints, build signer-independent splits.",
    deliverables: ["Keypoint dataset", "Split manifest"],
    depends_on: ["M1"],
    effort_hours: 48,
    on_critical_path: true,
    status: "done",
    completed_at: ts(-18),
    checklist_item_ids: ["data"],
  }),
  ms(3, 1, "M3", "Baseline + GRU model training", -19, 8, {
    description: "Train a logistic-regression baseline and a 2-layer GRU on keypoint sequences.",
    deliverables: ["Training notebook", "Baseline results table"],
    depends_on: ["M2"],
    effort_hours: 56,
    on_critical_path: true,
    status: "in_progress",
    checklist_item_ids: ["method", "baseline"],
  }),
  ms(4, 1, "M4", "Usability study protocol & ethics", -10, 14, {
    description: "Write the study protocol and get department ethics sign-off.",
    deliverables: ["Protocol", "Consent form"],
    depends_on: ["M1"],
    effort_hours: 16,
    slack_days: 12,
    status: "in_progress",
  }),
  ms(5, 1, "M5", "Real-time web demo", 9, 32, {
    description: "React app with webcam capture, ONNX inference and live captions.",
    deliverables: ["Web demo", "Latency benchmark"],
    depends_on: ["M3"],
    effort_hours: 40,
    on_critical_path: true,
    checklist_item_ids: ["demo"],
  }),
  ms(6, 1, "M6", "Usability study with participants", 33, 46, {
    description: "Run sessions with 5+ participants and analyse SUS scores.",
    deliverables: ["Study data", "SUS analysis"],
    depends_on: ["M4", "M5"],
    effort_hours: 24,
    slack_days: 8,
    checklist_item_ids: ["evaluation"],
  }),
  ms(7, 1, "M7", "Final report & viva preparation", 47, 68, {
    description: "Write the report, record the demo video, prepare slides.",
    deliverables: ["Final report", "Slides", "Demo video"],
    depends_on: ["M5", "M6"],
    effort_hours: 36,
    on_critical_path: true,
    checklist_item_ids: ["report"],
  }),
  ms(8, 2, "M1", "Dataset & field photo collection", -35, -14, { status: "done", completed_at: ts(-12), on_critical_path: true }),
  ms(9, 2, "M2", "MobileNetV3 transfer learning", -13, 12, { status: "in_progress", depends_on: ["M1"], on_critical_path: true }),
  ms(10, 2, "M3", "TFLite conversion & Android app", 13, 34, { depends_on: ["M2"], on_critical_path: true }),
  ms(11, 2, "M4", "Field evaluation & report", 35, 47, { depends_on: ["M3"], on_critical_path: true }),
];

// Fill the plan proposal with the shifted milestones of project 1.
(proposals[1].payload as { milestones: unknown[] }).milestones = milestones
  .filter((m) => m.project_id === 1)
  .map((m) => {
    const shift = m.status === "done" ? 0 : 4;
    const s = addDays(parseDate(m.start_date), m.key === "M3" ? 0 : shift);
    const e = addDays(parseDate(m.due_date), shift);
    return {
      key: m.key,
      title: m.title,
      description: m.description,
      deliverables: m.deliverables,
      depends_on: m.depends_on,
      effort_hours: m.effort_hours,
      start_date: toISODate(s),
      due_date: toISODate(e),
      on_critical_path: m.on_critical_path,
      slack_days: m.key === "M7" ? 6 : m.slack_days,
      checklist_item_ids: m.checklist_item_ids,
    };
  });

export const datasets: DatasetCandidate[] = [
  {
    id: 1,
    project_id: 1,
    source: "zenodo",
    name: "INCLUDE: Indian Lexicon Sign Language Dataset",
    url: "https://zenodo.org/records/4010759",
    license: "CC BY 4.0",
    size: "4,287 videos · 263 signs · 56 GB",
    modality: "Video",
    description: "Isolated ISL signs recorded by deaf students, with an INCLUDE-50 subset.",
    fit_score: 94,
    rationale: "Only large public ISL dataset; INCLUDE-50 overlaps 31 of our 40 target signs and is signer-labelled, which enables a signer-independent split.",
    link_ok: true,
    verified_at: ts(-40),
    status: "shortlisted",
    created_at: ts(-44),
  },
  {
    id: 2,
    project_id: 1,
    source: "huggingface",
    name: "WLASL (Word-Level American Sign Language)",
    url: "https://huggingface.co/datasets/Voxel51/WLASL",
    license: "C-UDA (non-commercial)",
    size: "21,083 videos · 2,000 glosses",
    modality: "Video",
    description: "Large word-level ASL dataset, useful for pre-training a keypoint encoder.",
    fit_score: 71,
    rationale: "Different sign language, but good for pre-training pose dynamics before fine-tuning on ISL.",
    link_ok: true,
    verified_at: ts(-40),
    status: "shortlisted",
    created_at: ts(-44),
  },
  {
    id: 3,
    project_id: 1,
    source: "kaggle",
    name: "Indian Sign Language (ISL) alphabet images",
    url: "https://www.kaggle.com/datasets/prathumarikeri/indian-sign-language-isl",
    license: "CC0",
    size: "42,000 images · 35 classes",
    modality: "Image",
    description: "Static hand-shape images for ISL letters and digits.",
    fit_score: 48,
    rationale: "Static fingerspelling only; does not cover dynamic word signs. Could help hand-shape augmentation.",
    link_ok: true,
    verified_at: ts(-40),
    status: "suggested",
    created_at: ts(-44),
  },
  {
    id: 4,
    project_id: 1,
    source: "web",
    name: "ISL-CSLTR continuous sentences",
    url: "https://data.mendeley.com/datasets/kcmpdxky7p/1",
    license: "CC BY 4.0",
    size: "700 videos · 100 sentences",
    modality: "Video",
    description: "Continuous ISL sentences with gloss annotations.",
    fit_score: 39,
    rationale: "Continuous translation is out of scope; keep for future work only.",
    link_ok: null,
    verified_at: null,
    status: "suggested",
    created_at: ts(-44),
  },
  {
    id: 5,
    project_id: 1,
    source: "uci",
    name: "Australian Sign Language signs (Auslan)",
    url: "https://archive.ics.uci.edu/dataset/115/australian+sign+language+signs",
    license: "CC BY 4.0",
    size: "2,565 samples · 95 signs",
    modality: "Glove sensors",
    description: "Data-glove recordings of Auslan signs.",
    fit_score: 18,
    rationale: "Sensor-glove modality does not match webcam input.",
    link_ok: false,
    verified_at: ts(-40),
    status: "rejected",
    created_at: ts(-44),
  },
];

export const papers: Paper[] = [
  {
    id: 1,
    project_id: 1,
    title: "INCLUDE: A Large Scale Dataset for Indian Sign Language Recognition",
    url: "https://doi.org/10.1145/3394171.3413528",
    year: 2020,
    venue: "ACM Multimedia",
    authors: "Sridhar, Ganesan, Kumar, Khapra",
    cited_by: 182,
    summary: "Introduces INCLUDE and benchmarks pose-based and CNN-LSTM models.",
    relevance: "Our primary dataset and baseline numbers come from this paper.",
    created_at: ts(-44),
  },
  {
    id: 2,
    project_id: 1,
    title: "Word-level Deep Sign Language Recognition from Video: A New Large-scale Dataset and Methods Comparison",
    url: "https://arxiv.org/abs/1910.11006",
    year: 2020,
    venue: "WACV",
    authors: "Li, Rodriguez Opazo, Yu, Li",
    cited_by: 612,
    summary: "WLASL dataset; compares appearance-based I3D and pose-based TGCN.",
    relevance: "Shows pose-based models are competitive and much cheaper - supports our keypoint design.",
    created_at: ts(-44),
  },
  {
    id: 3,
    project_id: 1,
    title: "MediaPipe Holistic: Simultaneous Face, Hand and Pose Prediction on Device",
    url: "https://arxiv.org/abs/2006.10214",
    year: 2020,
    venue: "CVPR Workshops",
    authors: "Grishchenko, Bazarevsky et al.",
    cited_by: 1240,
    summary: "Real-time on-device landmark model.",
    relevance: "Our feature extractor; justifies real-time CPU feasibility.",
    created_at: ts(-44),
  },
  {
    id: 4,
    project_id: 1,
    title: "Sign Language Recognition, Generation, and Translation: An Interdisciplinary Perspective",
    url: "https://arxiv.org/abs/1908.08597",
    year: 2019,
    venue: "ASSETS",
    authors: "Bragg et al.",
    cited_by: 540,
    summary: "Position paper on deaf-community involvement in SLR research.",
    relevance: "Guides our usability study and ethics framing.",
    created_at: ts(-44),
  },
];

export const checklists: Checklist[] = [
  {
    id: 1,
    slug: "nndl-final-year",
    name: "NNDL final-year project",
    description: "Department rubric for Neural Networks & Deep Learning projects.",
    is_default: true,
    updated_at: ts(-20),
    items: [
      { id: "problem", title: "Clear problem statement", description: "Problem, users and motivation are specific and measurable.", stage: "proposal", weight: 10, evidence: "Problem statement section" },
      { id: "lit-review", title: "Literature review", description: "At least 5 relevant papers compared against the approach.", stage: "proposal", weight: 10, evidence: "Related-work table with citations" },
      { id: "data", title: "Dataset and preprocessing", description: "Dataset source, licence, size, splits and preprocessing are documented.", stage: "midterm", weight: 15, evidence: "Data section, split manifest" },
      { id: "baseline", title: "Baseline results", description: "A simple baseline is trained and reported.", stage: "midterm", weight: 10, evidence: "Results table" },
      { id: "method", title: "Model design and justification", description: "Architecture is described and choices are justified.", stage: "midterm", weight: 15, evidence: "Method section, diagrams" },
      { id: "evaluation", title: "Evaluation and ablations", description: "Proper metrics, held-out test set and at least one ablation.", stage: "final", weight: 15, evidence: "Evaluation section" },
      { id: "demo", title: "Working demo", description: "A demo that runs end-to-end.", stage: "final", weight: 10, evidence: "Demo video or repo instructions" },
      { id: "report", title: "Report quality", description: "Well structured, cited, reproducible.", stage: "final", weight: 10, evidence: "Final report PDF" },
      { id: "ethics", title: "Ethics and limitations", description: "Discusses bias, privacy and limitations.", stage: "any", weight: 5, evidence: "Limitations section" },
    ],
  },
  {
    id: 2,
    slug: "agentic-ai-capstone",
    name: "Agentic AI capstone",
    description: "Checklist for agent-based application projects.",
    is_default: false,
    updated_at: ts(-30),
    items: [
      { id: "agent-design", title: "Agent design", description: "Agents, tools and control loop are documented.", stage: "proposal", weight: 20, evidence: "Architecture diagram" },
      { id: "tools", title: "Tool integration", description: "Real external tools with error handling.", stage: "midterm", weight: 25, evidence: "Code and traces" },
      { id: "safety", title: "Human-in-the-loop safety", description: "Side effects require approval.", stage: "midterm", weight: 20, evidence: "Approval flow demo" },
      { id: "evals", title: "Evaluation harness", description: "Automated evals with a fixed test set.", stage: "final", weight: 25, evidence: "Eval report" },
      { id: "cost", title: "Cost and latency analysis", description: "Token usage and latency are measured.", stage: "final", weight: 10, evidence: "Usage dashboard" },
    ],
  },
];

export const submissions: Submission[] = [
  {
    id: 1,
    project_id: 1,
    milestone_id: 1,
    stage: "proposal",
    kind: "pdf",
    title: "Project proposal v2.pdf",
    file_path: "uploads/1/proposal-v2.pdf",
    url: null,
    text: "",
    created_by: 1,
    created_at: ts(-43),
  },
  {
    id: 2,
    project_id: 1,
    milestone_id: 3,
    stage: "midterm",
    kind: "github",
    title: "demo-team/signbridge @ main",
    file_path: null,
    url: "https://github.com/demo-team/signbridge",
    text: "",
    created_by: 1,
    created_at: ts(-5),
  },
];

export const reviews: Review[] = [
  {
    id: 1,
    project_id: 1,
    submission_id: 1,
    checklist_id: 1,
    run_id: 4,
    overall_score: 58,
    verdict: "Needs work",
    summary: "A promising proposal with a clear motivation, but the literature review is thin and the dataset plan is not specific yet.",
    schedule_status: "on_track",
    status: "done",
    created_at: ts(-43, 14),
    strengths: ["Strong motivation grounded in a real classroom need", "Realistic scope for the team size"],
    next_actions: ["Add at least 3 more papers with a comparison table", "Name the dataset and licence", "Define a signer-independent test split"],
    items: [
      { item_id: "problem", title: "Clear problem statement", status: "met", score: 0.9, evidence: "\"Hearing-impaired students struggle to follow live lectures because interpreters are scarce.\"", feedback: "Clear and specific. Add who the users are in numbers if possible." },
      { item_id: "lit-review", title: "Literature review", status: "partial", score: 0.4, evidence: "Only two papers are cited (WLASL, MediaPipe).", feedback: "Add INCLUDE (Sridhar et al. 2020) and at least two ISL-specific works." },
      { item_id: "ethics", title: "Ethics and limitations", status: "missing", score: 0, evidence: "No section on consent or data privacy.", feedback: "Describe how participant video will be stored and deleted." },
    ],
  },
  {
    id: 2,
    project_id: 1,
    submission_id: 2,
    checklist_id: 1,
    run_id: 7,
    overall_score: 76,
    verdict: "On track",
    summary:
      "Good midterm progress. The keypoint pipeline and signer-independent splits are solid and well documented. The GRU model is training but results are not in the repo yet, and ethics approval is still pending.",
    schedule_status: "on_track",
    status: "done",
    created_at: ts(-5, 11, 40),
    strengths: [
      "Reproducible keypoint extraction with a frozen split manifest",
      "Baseline results reported with per-signer breakdown",
      "Clean repo structure and a working README",
    ],
    next_actions: [
      "Commit GRU training results and a confusion matrix by the M3 due date",
      "Add one ablation (with vs without hand-keypoint normalisation)",
      "Submit the ethics form this week so M6 is not blocked",
      "Add a Limitations section draft to the report",
    ],
    items: [
      { item_id: "problem", title: "Clear problem statement", status: "met", score: 1, evidence: "README: \"SignBridge recognises 40 high-frequency classroom ISL signs...\"", feedback: "Matches the accepted scope v2." },
      { item_id: "lit-review", title: "Literature review", status: "met", score: 0.85, evidence: "docs/related-work.md compares 6 papers in a table.", feedback: "Good. Add citation counts or venue tiers to strengthen it." },
      { item_id: "data", title: "Dataset and preprocessing", status: "met", score: 0.95, evidence: "data/splits.json - 'split by signer_id, seed 42'; INCLUDE-50 licence noted.", feedback: "Excellent; this split will hold up at the viva." },
      { item_id: "baseline", title: "Baseline results", status: "met", score: 0.8, evidence: "results/baseline.md: logistic regression 61.2% top-1 on held-out signers.", feedback: "Report the confidence interval across folds." },
      { item_id: "method", title: "Model design and justification", status: "partial", score: 0.6, evidence: "models/gru.py exists, but no description or diagram in docs.", feedback: "Explain why a GRU over keypoints instead of a 3D CNN, with the latency argument." },
      { item_id: "evaluation", title: "Evaluation and ablations", status: "partial", score: 0.35, evidence: "Only baseline evaluated so far.", feedback: "Planned for M5-M6; add at least one ablation now." },
      { item_id: "demo", title: "Working demo", status: "na", score: 0, evidence: "Not due at midterm.", feedback: "Due with M5." },
      { item_id: "report", title: "Report quality", status: "partial", score: 0.5, evidence: "Report skeleton in docs/report.md with 3 of 7 sections.", feedback: "Start writing the Method section while training runs." },
      { item_id: "ethics", title: "Ethics and limitations", status: "missing", score: 0.1, evidence: "Ethics form mentioned in TODO.md but not submitted.", feedback: "Submit this week: it blocks the usability study." },
    ],
  },
];

export const nudges: Nudge[] = [
  {
    id: 1,
    project_id: 1,
    kind: "checkin",
    health: "on_track",
    title: "Weekly check-in: 9 commits, M3 on schedule",
    body: "9 new commits since Monday, mostly in `models/` and `train.py`. M3 (model training) is due in 8 days and looks on schedule. Consider committing intermediate GRU results so the reviewer can see them.",
    data: { commits: 9 },
    read: false,
    created_at: ts(-2, 9),
  },
  {
    id: 2,
    project_id: 1,
    kind: "deadline",
    health: "at_risk",
    title: "Ethics approval is on the path to the usability study",
    body: "M4 (study protocol & ethics) has 12 days of slack, but M6 cannot start without it. Submit the ethics form this week.",
    data: {},
    read: false,
    created_at: ts(-1, 9),
  },
  {
    id: 3,
    project_id: 1,
    kind: "review",
    health: "on_track",
    title: "Midterm review scored 76 / 100",
    body: "The Progress Reviewer finished your midterm review. 4 next actions were suggested.",
    data: { review_id: 2 },
    read: true,
    created_at: ts(-5, 11, 41),
  },
  {
    id: 4,
    project_id: 2,
    kind: "checkin",
    health: "at_risk",
    title: "No commits for 9 days",
    body: "M2 (transfer learning) is due in 12 days and there has been no repository activity for 9 days.",
    data: {},
    read: false,
    created_at: ts(-1, 9),
  },
];

let stepId = 1000;
function step(run_id: number, idx: number, type: AgentStep["type"], payload: Record<string, unknown>, tool: string | null = null, latency_ms: number | null = null, at = ts(-5, 11, 30)): AgentStep {
  return { id: stepId++, run_id, idx, type, tool, payload, latency_ms, created_at: at };
}

function run(id: number, agent: string, trigger: string, task: string, startOffset: number, durationS: number, tokens: [number, number], cost: number, extra: Partial<AgentRun> = {}): AgentRun {
  const start = new Date(ts(startOffset, 11, 30));
  return {
    id,
    project_id: 1,
    agent,
    parent_run_id: null,
    trigger,
    model: agent === "mentor" ? "claude-sonnet-5-5" : "claude-opus-5-5",
    task,
    status: "done",
    final_text: "",
    input_tokens: tokens[0],
    output_tokens: tokens[1],
    cache_read_tokens: Math.round(tokens[0] * 0.6),
    cost_usd: cost,
    error: null,
    started_at: start.toISOString(),
    finished_at: new Date(start.getTime() + durationS * 1000).toISOString(),
    ...extra,
  };
}

export const runs: AgentRun[] = [
  run(1, "scope", "api", "Refine the initial idea into a scope", -52, 41, [18200, 3900], 0.19),
  run(2, "datasets", "api", "Find datasets and prior work for ISL recognition", -44, 96, [52400, 6800], 0.42),
  run(3, "planner", "api", "Plan milestones to the deadline", -43, 38, [21000, 4200], 0.21),
  run(4, "reviewer", "review", "Review submission #1 against NNDL checklist", -43, 64, [31000, 5200], 0.29),
  run(5, "mentor", "checkin", "Weekly autonomous check-in", -9, 12, [6400, 900], 0.03, { model: "claude-haiku-5-5" }),
  run(6, "mentor", "chat", "How should we split our data so the evaluation is fair?", -6, 18, [9800, 1400], 0.06),
  run(7, "reviewer", "review", "Review submission #2 (GitHub) against NNDL checklist", -5, 88, [46800, 7100], 0.41),
  run(8, "mentor", "chat", "Can you tighten our scope for the evaluation?", -1, 9, [7200, 800], 0.04),
  run(9, "scope", "delegate", "Tighten the evaluation protocol and latency target", -1, 33, [19400, 3600], 0.18, { parent_run_id: 8 }),
  run(10, "planner", "api", "Re-plan after data collection slipped", -1, 29, [17600, 3100], 0.16),
  run(11, "mentor", "checkin", "Weekly autonomous check-in", -2, 14, [6900, 1000], 0.03, { model: "claude-haiku-5-5", final_text: "On track." }),
];

export const steps: AgentStep[] = [
  step(7, 0, "thinking", { text: "I need the checklist first, then I will inspect the repository and match each checklist item to evidence." }),
  step(7, 1, "tool_call", { input: { checklist_id: 1 } }, "get_checklist"),
  step(7, 2, "tool_result", { ok: true, summary: "NNDL final-year project: 9 items, total weight 100", output: { items: 9 } }, "get_checklist", 42),
  step(7, 3, "tool_call", { input: { url: "https://github.com/demo-team/signbridge" } }, "inspect_github_repo"),
  step(7, 4, "tool_result", { ok: true, summary: "38 files, 47 commits, last push 1 day ago; README, docs/, data/splits.json, models/gru.py", output: { files: 38, commits: 47 } }, "inspect_github_repo", 1830),
  step(7, 5, "thinking", { text: "The split manifest is signer-independent, which satisfies the data item. The method item is only partially met: code exists but no written justification." }),
  step(7, 6, "tool_call", { input: { item_id: "data", status: "met", score: 0.95 } }, "assess_item"),
  step(7, 7, "tool_result", { ok: true, summary: "Recorded 'data' as met (0.95)" }, "assess_item", 8),
  step(7, 8, "tool_call", { input: { item_id: "method", status: "partial", score: 0.6 } }, "assess_item"),
  step(7, 9, "tool_result", { ok: true, summary: "Recorded 'method' as partial (0.6)" }, "assess_item", 7),
  step(7, 10, "tool_call", { input: { item_id: "ethics", status: "missing", score: 0.1 } }, "assess_item"),
  step(7, 11, "tool_result", { ok: true, summary: "Recorded 'ethics' as missing (0.1)" }, "assess_item", 6),
  step(7, 12, "tool_call", { input: { overall_score: 76, verdict: "On track" } }, "finalize_review"),
  step(7, 13, "tool_result", { ok: true, summary: "Review #2 saved: 76/100, On track", output: { review_id: 2 } }, "finalize_review", 21),
  step(7, 14, "text", { text: "Midterm review complete: **76/100, on track**. The data pipeline is the strongest part; submit the ethics form this week." }),
  step(8, 0, "thinking", { text: "The student wants a tighter evaluation. That is a scope change, so I will delegate to the Scope Refiner." }),
  step(8, 1, "tool_call", { input: {} }, "get_project_state"),
  step(8, 2, "tool_result", { ok: true, summary: "Scope v2 accepted; M3 in progress; latest review 76" }, "get_project_state", 35),
  step(8, 3, "delegate", { to_agent: "scope", task: "Tighten the evaluation protocol and latency target", child_run_id: 9 }),
  step(8, 4, "text", { text: "I asked the Scope Refiner to tighten the evaluation. Its proposal is waiting for your approval." }),
  step(9, 0, "thinking", { text: "Signer-independent cross-validation is the standard in INCLUDE and WLASL. I will look for recent ISL benchmarks to justify it." }),
  step(9, 1, "tool_call", { input: { query: "signer independent sign language recognition evaluation" } }, "search_papers"),
  step(9, 2, "tool_result", { ok: true, summary: "Found 8 papers (OpenAlex); top: INCLUDE (182 cites)" }, "search_papers", 940),
  step(9, 3, "tool_call", { input: { title: "Add a signer-independent evaluation protocol..." } }, "propose_scope"),
  step(9, 4, "tool_result", { ok: true, summary: "Proposal #101 created (draft)" }, "propose_scope", 25),
  step(9, 5, "proposal", { proposal_id: 101, kind: "scope", title: "Add a signer-independent evaluation protocol and tighten the latency target" }),
];

export const chat: ChatMessage[] = [
  { id: 1, project_id: 1, role: "user", content: "How should we split our data so the evaluation is fair?", agent: null, run_id: null, created_at: ts(-6, 11, 29) },
  {
    id: 2,
    project_id: 1,
    role: "assistant",
    content:
      "Split **by signer**, not by clip. If the same person appears in train and test, the model learns their hands, not the signs, and accuracy looks 15-20 points better than it really is.\n\n1. Group clips by `signer_id`.\n2. Hold out 2 signers for test and 1 for validation.\n3. Freeze the split in `data/splits.json` and never tune on test.\n\nINCLUDE (Sridhar et al. 2020) reports both settings, so you can compare directly.",
    agent: "mentor",
    run_id: 6,
    created_at: ts(-6, 11, 30),
  },
  { id: 3, project_id: 1, role: "user", content: "Can you tighten our scope for the evaluation?", agent: null, run_id: null, created_at: ts(-1, 15, 19) },
  {
    id: 4,
    project_id: 1,
    role: "assistant",
    content: "I asked the **Scope Refiner** to tighten the evaluation. It proposes a signer-independent 5-fold protocol and a 300 ms latency target. The proposal is waiting in the Scope tab for your approval.",
    agent: "mentor",
    run_id: 8,
    created_at: ts(-1, 15, 20),
  },
];

export const tools: ToolInfo[] = [
  { name: "get_project_state", description: "Read the project's scope, plan, datasets and latest review.", requires_approval: false },
  { name: "delegate", description: "Hand a sub-task to a specialist agent and wait for its result.", requires_approval: false },
  { name: "search_papers", description: "Search OpenAlex for papers with citation counts.", requires_approval: false },
  { name: "search_arxiv", description: "Search arXiv preprints.", requires_approval: false },
  { name: "propose_scope", description: "Create a scope proposal for the student to accept, edit or reject.", requires_approval: true },
  { name: "search_hf_datasets", description: "Search the Hugging Face Hub for datasets.", requires_approval: false },
  { name: "get_hf_dataset_card", description: "Read a Hugging Face dataset card (licence, size, splits).", requires_approval: false },
  { name: "verify_url", description: "Check that a link resolves (HTTP 200) and record when.", requires_approval: false },
  { name: "save_dataset_candidate", description: "Save a dataset candidate with fit score and rationale.", requires_approval: false },
  { name: "save_paper", description: "Save a related paper.", requires_approval: false },
  { name: "schedule_milestones", description: "Deterministic CPM scheduler: fits milestones to the deadline and finds the critical path.", requires_approval: false },
  { name: "propose_plan", description: "Create a milestone plan proposal for approval.", requires_approval: true },
  { name: "get_checklist", description: "Load the review checklist and its weights.", requires_approval: false },
  { name: "read_submission", description: "Read the submitted text or extracted PDF.", requires_approval: false },
  { name: "inspect_github_repo", description: "List files, commits and README of a GitHub repository.", requires_approval: false },
  { name: "assess_item", description: "Record the assessment of one checklist item with evidence.", requires_approval: false },
  { name: "finalize_review", description: "Compute the weighted score and save the review.", requires_approval: false },
];

const prompt = (who: string, job: string) =>
  `You are ${who}, part of ProjectPilot, an academic project mentor for final-year university students.\n\n## Your job\n${job}\n\n## Rules\n- Be concrete and specific to this project. Never invent datasets, papers or links; use your tools.\n- Prefer small, achievable scopes that fit the team's weekly hours and deadline.\n- Anything that changes the project (scope, plan) must go through a proposal for the student to approve.\n- Write in plain, encouraging English. Use short paragraphs and bullet points.`;

export const agentConfigs: AgentConfig[] = [
  { key: "mentor", name: "Mentor", description: "Chat entry point. Answers directly or delegates to a specialist.", system_prompt: prompt("the Mentor (orchestrator)", "Answer the team's questions about their project. When a request needs specialist work (scope, datasets, planning, review), delegate it with the `delegate` tool and summarise the result."), model: "claude-sonnet-5-5", effort: "medium", tools: ["get_project_state", "delegate"], max_steps: 8, enabled: true, updated_at: ts(-3) },
  { key: "scope", name: "Scope Refiner", description: "Turns a rough idea into a SMART problem statement, objectives, scope, deliverables, feasibility and risks.", system_prompt: prompt("the Scope Refiner", "Turn a rough project idea into a SMART scope: problem statement, objectives, in and out of scope, deliverables, success metrics, risks with mitigations, and a 0-100 feasibility score."), model: "claude-opus-5-5", effort: "high", tools: ["get_project_state", "search_papers", "propose_scope"], max_steps: 10, enabled: true, updated_at: ts(-3) },
  { key: "datasets", name: "Dataset Scout", description: "Finds real datasets and prior work, verifies every link, ranks by fit.", system_prompt: prompt("the Dataset Scout", "Find real, accessible datasets and relevant prior work. Verify every link with `verify_url`, record licence and size, and rank datasets by fit (0-100) with a one-line rationale."), model: "claude-opus-5-5", effort: "medium", tools: ["search_hf_datasets", "get_hf_dataset_card", "search_papers", "search_arxiv", "verify_url", "save_dataset_candidate", "save_paper"], max_steps: 16, enabled: true, updated_at: ts(-3) },
  { key: "planner", name: "Milestone Planner", description: "Builds a work breakdown with dependencies; the scheduler fits it to the deadline.", system_prompt: prompt("the Milestone Planner", "Break the accepted scope into 5-9 milestones with dependencies and effort in hours. Call `schedule_milestones` to fit them to the deadline, then `propose_plan`."), model: "claude-opus-5-5", effort: "medium", tools: ["get_project_state", "schedule_milestones", "propose_plan"], max_steps: 8, enabled: true, updated_at: ts(-3) },
  { key: "reviewer", name: "Progress Reviewer", description: "Reviews a submission against the checklist with quoted evidence, scores it, compares with the plan.", system_prompt: prompt("the Progress Reviewer", "Assess every checklist item for the submission's stage. Quote evidence, mark met/partial/missing/na, score 0-1, give one actionable piece of feedback per item, then finalise the review."), model: "claude-opus-5-5", effort: "high", tools: ["get_checklist", "read_submission", "inspect_github_repo", "assess_item", "finalize_review"], max_steps: 20, enabled: true, updated_at: ts(-3) },
];
