"""Response bodies captured from live API calls (Dec 2026), trimmed to the fields our parsers read."""

HF_DATASETS = [
    {
        "_id": "621ffdd236468d709f181d58",
        "id": "stanfordnlp/imdb",
        "author": "stanfordnlp",
        "cardData": {
            "license": ["other"],
            "pretty_name": "IMDB",
            "dataset_info": {
                "splits": [
                    {"name": "train", "num_bytes": 33432823, "num_examples": 25000},
                    {"name": "test", "num_bytes": 32650685, "num_examples": 25000},
                ]
            },
        },
        "disabled": False,
        "gated": False,
        "lastModified": "2024-01-04T12:05:42.000Z",
        "likes": 556,
        "private": False,
        "description": '\n\t\n\t\t\n\t\n\t\n\t\tDataset Card for "imdb"\n\t\n\nLarge Movie Review Dataset.',
        "downloads": 133093,
        "tags": [
            "task_categories:text-classification",
            "task_ids:sentiment-classification",
            "language:en",
            "license:other",
            "size_categories:100K<n<1M",
            "format:parquet",
            "modality:text",
            "library:datasets",
            "region:us",
        ],
        "createdAt": "2022-03-02T23:29:22.000Z",
    },
    {
        "_id": "649c0b439c7dc132e7154547",
        "id": "MoritzLaurer/sentiment_economy_news",
        "author": "MoritzLaurer",
        "cardData": {"dataset_info": {"splits": [{"name": "train", "num_examples": 3000}]}},
        "gated": False,
        "lastModified": "2023-06-28T10:28:33.000Z",
        "likes": 9,
        "description": '\n\tDataset Card for "sentiment_economy_news"\n\nMore Information needed\n',
        "downloads": 168,
        "tags": ["size_categories:1K<n<10K", "format:parquet", "modality:text", "region:us"],
    },
]

HF_CARD = """---
annotations_creators:
- expert-generated
language:
- en
license:
- other
size_categories:
- 10K<n<100K
task_categories:
- text-classification
pretty_name: IMDB
---

# Dataset Card for "imdb"

Large Movie Review Dataset. This is a dataset for binary sentiment classification.
"""

OPENALEX_WORKS = {
    "meta": {"count": 133388, "page": 1, "per_page": 2},
    "results": [
        {
            "id": "https://openalex.org/W4415609275",
            "doi": "https://doi.org/10.1038/s41598-025-22064-5",
            "title": "Optimal architecture for a sentiment analysis transformer",
            "display_name": "Optimal architecture for a sentiment analysis transformer",
            "publication_year": 2025,
            "cited_by_count": 14,
            "primary_location": {
                "landing_page_url": "https://doi.org/10.1038/s41598-025-22064-5",
                "pdf_url": "https://www.nature.com/articles/s41598-025-22064-5.pdf",
                "source": {"display_name": "Scientific Reports", "type": "journal"},
            },
            "open_access": {"is_oa": True},
            "authorships": [
                {"author_position": "first", "author": {"display_name": "Wiam Saidi"}},
                {"author_position": "last", "author": {"display_name": "Second Author"}},
            ],
            "abstract_inverted_index": {"Sentiment": [0], "analysis": [1], "is": [2], "hard.": [3]},
        },
        {
            "id": "https://openalex.org/W2000000001",
            "doi": None,
            "display_name": "A workshop paper without DOI",
            "publication_year": 2019,
            "cited_by_count": 0,
            "primary_location": {
                "landing_page_url": "https://example.org/paper",
                "source": None,
                "raw_source_name": "Proceedings of ACL 2021 (Short Papers)",
            },
            "authorships": [{"author": {"display_name": f"Author {i}"}} for i in range(7)],
            "abstract_inverted_index": None,
        },
    ],
    "group_by": [],
}

ARXIV_FEED = """<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/" xmlns:arxiv="http://arxiv.org/schemas/atom" xmlns="http://www.w3.org/2005/Atom">
  <id>https://arxiv.org/api/+Fh5WIlP/odJqIcPvh24r4SxCN4</id>
  <title>arXiv Query: search_query=all:sentiment</title>
  <opensearch:totalResults>7090</opensearch:totalResults>
  <entry>
    <id>http://arxiv.org/abs/1912.02387v1</id>
    <title>SemEval-2015 Task 10: Sentiment Analysis
      in Twitter</title>
    <updated>2019-12-05T05:08:36Z</updated>
    <link href="https://arxiv.org/abs/1912.02387v1" rel="alternate" type="text/html"/>
    <link href="https://arxiv.org/pdf/1912.02387v1" rel="related" type="application/pdf" title="pdf"/>
    <summary>In this paper, we describe the 2015 iteration of the SemEval shared task on Sentiment Analysis
    in Twitter.</summary>
    <category term="cs.CL" scheme="http://arxiv.org/schemas/atom"/>
    <published>2019-12-05T05:08:36Z</published>
    <arxiv:primary_category term="cs.CL"/>
    <arxiv:journal_ref>SemEval-2015</arxiv:journal_ref>
    <author><name>Sara Rosenthal</name></author>
    <author><name>Saif M Mohammad</name></author>
  </entry>
</feed>
"""

GITHUB_REPO = {
    "full_name": "ana/sentiment",
    "description": "Review sentiment classifier",
    "html_url": "https://github.com/ana/sentiment",
    "default_branch": "main",
    "stargazers_count": 3,
    "forks_count": 0,
    "open_issues_count": 1,
    "license": {"key": "mit", "name": "MIT License", "spdx_id": "MIT"},
    "pushed_at": "2026-12-10T18:50:38Z",
    "created_at": "2026-10-01T20:11:02Z",
    "language": "Python",
    "topics": ["nlp"],
    "archived": False,
}

GITHUB_CONTENTS = [
    {"name": ".github", "path": ".github", "type": "dir"},
    {"name": "LICENSE", "path": "LICENSE", "type": "file"},
    {"name": "README.md", "path": "README.md", "type": "file"},
    {"name": "requirements.txt", "path": "requirements.txt", "type": "file"},
    {"name": "notebooks", "path": "notebooks", "type": "dir"},
    {"name": "eda.ipynb", "path": "eda.ipynb", "type": "file"},
    {"name": "src", "path": "src", "type": "dir"},
    {"name": "tests", "path": "tests", "type": "dir"},
]

GITHUB_COMMITS = [
    {
        "sha": "075ac162dc62fc532037df0d98954ab840a97516",
        "commit": {
            "author": {"name": "Ana Lopez", "email": "ana@private.example", "date": "2026-12-10T17:09:56Z"},
            "committer": {"name": "GitHub", "email": "noreply@github.com", "date": "2026-12-10T17:09:56Z"},
            "message": "Add baseline model\n\nLogistic regression on TF-IDF",
        },
        "author": {"login": "ana"},
    },
    {
        "sha": "1111111dc62fc532037df0d98954ab840a97516",
        "commit": {
            "author": {"name": "Ben Ode", "email": "ben@private.example", "date": "2026-12-01T09:00:00Z"},
            "message": "Initial commit",
        },
        "author": None,
    },
]
