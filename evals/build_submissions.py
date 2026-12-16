"""Writes evals/gold/submissions.json: synthetic student reports with gold checklist labels.

The reports are SYNTHETIC: written by the ProjectPilot team to mimic real midterm/final reports. Each item
label (met / partial / missing) and each gold evidence sentence (verbatim from the report) is set by hand.
"""

import json
import sys
from collections import Counter

ITEMS = [
    "nndl-ml-capability",
    "nndl-model-choice",
    "nndl-dependencies",
    "nndl-mvp-scope",
    "ml-data-splits",
    "ml-baselines",
]

S = []

S.append(
    {
        "id": "s1-crop-disease",
        "title": "Crop disease detection - midterm report",
        "text": """[page 1]
Crop Disease Detection from Leaf Photos
Midterm report, team of three
1. Introduction
Smallholder farmers often notice that a tomato or potato plant looks unwell but cannot tell which disease it has until the damage has spread. Our project builds a phone-friendly classifier that names the disease from a single photo of a leaf, so that a farmer can act within days instead of weeks.
2. What the system learns
We fine-tuned a ResNet-50 convolutional network, pretrained on ImageNet, to classify 15 leaf conditions of tomato, potato and pepper plants. The last two residual blocks and a new classification head are trained with cross-entropy and label smoothing for 20 epochs on a single GPU in the lab. On the held-out test set the fine-tuned network reaches a macro-F1 of 0.94 and an accuracy of 95.8 percent.
[page 2]
3. Why these models
We compared three open-source backbones before settling on ResNet-50: MobileNetV3 was the fastest on a phone but lost four points of macro-F1, and a ViT-B/16 was only one point better than ResNet-50 while needing three times the memory. ResNet-50 is Apache-licensed through torchvision, runs on the lab GPUs, and can be exported to ONNX for the phone. We decided not to use a hosted vision API, because farmers in the target region often have poor connectivity and the photos would leave the device.
4. Data
The images come from the PlantVillage collection, which is distributed under a CC0 public-domain dedication, about 20,600 photos for our three crops. Many photos of the same physical leaf were taken from slightly different angles. To stop near-identical photos from appearing on both sides, we grouped images by leaf identifier before splitting and used a fixed random seed of 42 for a 70/15/15 split into training, validation and test groups.
[page 3]
5. Results so far
A majority-class predictor, which always answers "tomato late blight", reaches a macro-F1 of 0.04. A logistic regression on colour histograms reaches 0.61. Our fine-tuned ResNet-50 reaches 0.94, so the deep model adds a large gain over both simple references.
Confusion is concentrated between early blight and target spot on tomato leaves, which look similar under low light.
6. Next steps
We will collect 200 field photos with a local farmers' cooperative to test how far accuracy drops outside the lab images, and we will write the report chapter on related work.
""",
        "gold": {
            "nndl-ml-capability": [
                "met",
                "We fine-tuned a ResNet-50 convolutional network, pretrained on ImageNet, to classify 15 leaf conditions",
            ],
            "nndl-model-choice": [
                "met",
                "We compared three open-source backbones before settling on ResNet-50",
            ],
            "nndl-dependencies": ["partial", "distributed under a CC0 public-domain dedication"],
            "nndl-mvp-scope": ["missing", None],
            "ml-data-splits": [
                "met",
                "we grouped images by leaf identifier before splitting and used a fixed random seed of 42",
            ],
            "ml-baselines": [
                "met",
                'A majority-class predictor, which always answers "tomato late blight", reaches a macro-F1 of 0.04.',
            ],
        },
    }
)

S.append(
    {
        "id": "s2-study-chatbot",
        "title": "StudyBuddy chatbot - final report",
        "text": """[page 1]
StudyBuddy: a chatbot for exam revision
Final report
Overview
StudyBuddy is a web page where a student types a question about their course and gets an answer back. The page has a text box, a send button and a chat history, styled with our university colours.
How it works
When the student presses send, our Express server takes the message, adds the sentence "You are a helpful tutor" in front of it, and passes it to a hosted large language model API. Whatever text the API returns is shown in the chat window. We do not store the conversations.
[page 2]
Choice of model
We use the hosted model because it gives good answers and was easy to set up with the free credits we received.
Project scope and delivery
Our goal for the lab period was a working chat page that any student in the class can open. The minimum product was: sign in with the university account, ask a question, see the answer, and clear the history. All four features are finished and were demonstrated in week 10. Stretch goals that we did not attempt are uploading lecture slides, quizzes generated from the slides, and a mobile app. Voice input is out of scope.
[page 3]
Testing
We asked ten classmates to use the page for a week. Eight said they would use it again. Two found the answers too long.
Timeline
Weeks 1-3 design, weeks 4-8 building the page and server, weeks 9-10 testing and the demo. We finished on time.
""",
        "gold": {
            "nndl-ml-capability": ["missing", None],
            "nndl-model-choice": [
                "partial",
                "We use the hosted model because it gives good answers and was easy to set up with the free credits we received.",
            ],
            "nndl-dependencies": ["missing", None],
            "nndl-mvp-scope": [
                "met",
                "The minimum product was: sign in with the university account, ask a question, see the answer, and clear the history.",
            ],
            "ml-data-splits": ["missing", None],
            "ml-baselines": ["missing", None],
        },
    }
)

S.append(
    {
        "id": "s3-speech-emotion",
        "title": "Speech emotion recognition - final report",
        "text": """[page 1]
Recognising Emotion in Short Speech Clips
Final report
Abstract
We trained a small convolutional network on log-mel spectrograms to recognise eight emotions in short spoken sentences, and packaged it as a desktop demo that listens to the microphone and shows the predicted emotion.
1. Method
Each clip is resampled to 16 kHz, cut or padded to three seconds and converted to a 64-band log-mel spectrogram with librosa. A four-layer CNN with batch normalisation and dropout is trained from scratch with the Adam optimiser. The trained network reaches 71 percent accuracy and a macro-F1 of 0.69 on our test clips, measured over three training runs with different seeds (standard deviation 1.8 points).
[page 2]
2. Models considered
We kept the model small so that it runs on a laptop CPU in real time. Larger pretrained speech encoders were not tried.
3. Data and dependencies
We use the RAVDESS speech corpus (1,440 clips from 24 professional actors), released under the CC BY-NC-SA 4.0 licence, which allows our non-commercial coursework. Our own code depends on librosa (ISC licence), PyTorch (BSD-style licence) and Streamlit (Apache 2.0) for the demo. The system calls no external API. Hosting: the demo runs on any laptop with 4 GB of RAM and no GPU; training took 25 minutes on the lab GPU. Inference takes about 40 ms per clip on a laptop CPU.
4. Splitting the data
We shuffled all clips and split them randomly into 80 percent training and 20 percent test data. We are aware that the same actor appears in both parts, so our test score is probably optimistic for unseen speakers.
[page 3]
5. Comparison
As a reference we trained a support vector machine on averaged MFCC features, which reaches a macro-F1 of 0.52, well below the CNN.
6. Scope and outcome
The planned minimum product was a model that predicts one of eight emotions from a recorded clip and a demo that shows the prediction live. Both are complete and were shown in the lab in week 11. Stretch goals not done: emotion intensity, and a multilingual model. Out of scope: video and facial expressions.
""",
        "gold": {
            "nndl-ml-capability": [
                "met",
                "A four-layer CNN with batch normalisation and dropout is trained from scratch with the Adam optimiser.",
            ],
            "nndl-model-choice": [
                "partial",
                "We kept the model small so that it runs on a laptop CPU in real time.",
            ],
            "nndl-dependencies": [
                "met",
                "released under the CC BY-NC-SA 4.0 licence, which allows our non-commercial coursework",
            ],
            "nndl-mvp-scope": [
                "met",
                "The planned minimum product was a model that predicts one of eight emotions from a recorded clip",
            ],
            "ml-data-splits": [
                "partial",
                "We shuffled all clips and split them randomly into 80 percent training and 20 percent test data.",
            ],
            "ml-baselines": [
                "partial",
                "As a reference we trained a support vector machine on averaged MFCC features",
            ],
        },
    }
)

S.append(
    {
        "id": "s4-fake-news-extension",
        "title": "Fake news browser extension - midterm report",
        "text": """[page 1]
NewsCheck: a browser extension that flags dubious headlines
Midterm report
1. Idea
When a user opens a news article, NewsCheck reads the headline and the first paragraph and shows a small badge: likely reliable, uncertain, or likely misleading.
2. Current prototype
The extension sends the headline to an off-the-shelf zero-shot classification model downloaded from the Hugging Face Hub (facebook/bart-large-mnli) with the candidate labels "reliable news" and "misleading news". We have not trained or fine-tuned anything yet and we have not measured how often the badge is right.
[page 2]
3. Model selection
We chose an open-source zero-shot model rather than a hosted LLM API for three reasons: it is free to run, the headline never leaves our own server, and the 400 MB model answers in under a second on a CPU-only virtual machine. We also considered a fine-tuned RoBERTa, which we plan to train after the midterm if we find a labelled corpus.
4. Services we rely on
The extension uses the Chrome extension APIs, our own FastAPI server, and the Hugging Face Hub to download the model once. We have not yet checked the licences of these components or how much the server will cost.
[page 3]
5. Plan for the rest of the term
The minimum product is the badge working on three news sites. So far it works on one site; the other two use page layouts we cannot parse yet. We have not decided what is a stretch goal.
""",
        "gold": {
            "nndl-ml-capability": [
                "partial",
                "We have not trained or fine-tuned anything yet and we have not measured how often the badge is right.",
            ],
            "nndl-model-choice": [
                "met",
                "We chose an open-source zero-shot model rather than a hosted LLM API for three reasons",
            ],
            "nndl-dependencies": [
                "partial",
                "The extension uses the Chrome extension APIs, our own FastAPI server, and the Hugging Face Hub to download the model once.",
            ],
            "nndl-mvp-scope": ["partial", "The minimum product is the badge working on three news sites."],
            "ml-data-splits": ["missing", None],
            "ml-baselines": ["missing", None],
        },
    }
)

S.append(
    {
        "id": "s5-toxic-moderation",
        "title": "Toxic comment moderation - final report",
        "text": """[page 1]
Helping Forum Moderators Find Toxic Comments
Final report
1. Summary
We fine-tuned DistilBERT as a multi-label classifier for six kinds of toxicity and built a moderation queue that sorts new forum comments by predicted risk. On the held-out test set the model reaches a macro-averaged ROC AUC of 0.97 and a macro-F1 of 0.66 across the six labels.
2. Model choice
We chose DistilBERT (Apache 2.0) over BERT-base because it is 40 percent smaller and 60 percent faster with almost the same accuracy, which lets the queue score comments on the forum's existing CPU server. A hosted LLM was rejected for cost: scoring 50,000 comments a day would cost far more than the forum's budget, and comments would leave the forum's servers.
[page 2]
3. Data
We use the Jigsaw Toxic Comment Classification data (about 160,000 Wikipedia talk-page comments, released under CC0). Train, validation and test sets were fixed once with a stratified split by label combination and seed 13; duplicated comments were removed before splitting so that no text appears in two sets.
4. Dependencies and hosting
Models: DistilBERT from the Hugging Face Hub (Apache 2.0). Libraries: PyTorch (BSD), transformers (Apache 2.0), FastAPI (MIT). No external API is called at run time. Hosting needs one CPU server with 2 vCPUs and 2 GB of RAM for the classifier, plus the forum's existing PostgreSQL database; training needed one lab GPU for 50 minutes.
[page 3]
5. Comparison with simpler models
A classifier that never predicts toxicity scores a macro-F1 of 0.0. A TF-IDF logistic regression reaches a macro-F1 of 0.55 and our DistilBERT reaches 0.66.
6. Scope and timeline
The minimum product was the classifier and a moderation queue sorted by risk. The classifier is finished; the queue works but its reviewer actions are still being built, and the plan shows we need two weeks beyond the end of the lab period to finish them. Stretch goals: explanations for each flag, and support for Hindi comments.
""",
        "gold": {
            "nndl-ml-capability": [
                "met",
                "We fine-tuned DistilBERT as a multi-label classifier for six kinds of toxicity",
            ],
            "nndl-model-choice": [
                "met",
                "We chose DistilBERT (Apache 2.0) over BERT-base because it is 40 percent smaller",
            ],
            "nndl-dependencies": [
                "met",
                "Hosting needs one CPU server with 2 vCPUs and 2 GB of RAM for the classifier",
            ],
            "nndl-mvp-scope": [
                "partial",
                "the plan shows we need two weeks beyond the end of the lab period to finish them",
            ],
            "ml-data-splits": [
                "met",
                "Train, validation and test sets were fixed once with a stratified split by label combination and seed 13",
            ],
            "ml-baselines": [
                "met",
                "A TF-IDF logistic regression reaches a macro-F1 of 0.55 and our DistilBERT reaches 0.66.",
            ],
        },
    }
)

S.append(
    {
        "id": "s6-campus-navigation",
        "title": "Campus navigation app - final report",
        "text": """[page 1]
CampusWay: indoor and outdoor navigation for new students
Final report
1. Problem
New students lose time finding lecture halls, labs and offices across our campus, which has eleven buildings and several underground connections.
2. What we built
CampusWay is a mobile web app. The student picks a destination from a searchable list and sees a route drawn on a campus map, with photos of each turning point. Routes are computed with Dijkstra's shortest-path algorithm over a graph of 640 hand-mapped corridor and path segments.
[page 2]
3. Services and hosting
The app uses the Google Maps JavaScript API for the outdoor map tiles (API key restricted to our domain), Firebase for sign-in, and is hosted on Vercel's free tier. We did not look into the terms or limits of these services in detail.
4. Scope
The minimum product for the lab period was: search for a room, see the route, and follow photo directions between two buildings. All of it works and was tested by 15 first-year students in week 9. Stretch goals: accessibility routes without stairs, and live crowd information. Out of scope: a native app.
[page 3]
5. Evaluation
Students found their destination in a median of 4 minutes with CampusWay compared with 9 minutes with the paper map.
""",
        "gold": {
            "nndl-ml-capability": ["missing", None],
            "nndl-model-choice": ["missing", None],
            "nndl-dependencies": [
                "partial",
                "The app uses the Google Maps JavaScript API for the outdoor map tiles",
            ],
            "nndl-mvp-scope": [
                "met",
                "The minimum product for the lab period was: search for a room, see the route, and follow photo directions between two buildings.",
            ],
            "ml-data-splits": ["missing", None],
            "ml-baselines": ["missing", None],
        },
    }
)

for s in S:
    norm = " ".join(s["text"].split())
    for item, (label, snippet) in s["gold"].items():
        assert item in ITEMS
        assert (snippet is None) == (label == "missing"), (s["id"], item)
        if snippet:
            assert " ".join(snippet.split()) in norm, (s["id"], item, snippet)
    s["gold"] = {k: {"label": v[0], "evidence": v[1]} for k, v in s["gold"].items()}

out = {
    "description": "SYNTHETIC student reports written by the ProjectPilot team to mimic midterm and final "
    "reports, with hand-set gold labels (met / partial / missing) and one verbatim gold evidence sentence "
    "for every met or partial item. Items come from the nndl-lab-guidelines and ml-project checklists.",
    "items": ITEMS,
    "submissions": S,
}
json.dump(out, open(sys.argv[1], "w"), indent=1, ensure_ascii=False)
print(
    Counter(v["label"] for s in S for v in s["gold"].values()),
    sum(len(s["text"].split()) for s in S) // len(S),
    "words avg",
)
