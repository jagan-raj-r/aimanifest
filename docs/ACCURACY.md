# Accuracy

Measured on public repositories the tool had not seen, labelled by a separate AI agent that never saw the tool or its results. Each result is the first and only run on that repository. For a short summary, see the [README](../README.md). How each test is run is in [TESTING.md](../TESTING.md).

| Repository | Models in key | Found | Reported correctly |
|---|---|---|---|
| `huggingface/smolagents` | 17 | 82% | 100% |
| `HKUDS/LightRAG` | 48 | 58% | 100% |
| `mem0ai/mem0` | 42 | 83% | 100% |
| `stanfordnlp/dspy` | 26 | 31% | 100% |
| `assafelovic/gpt-researcher` | 60 | 83% | 94% |
| `crewAIInc/crewAI-examples` | 10 | 80% | 100% |

On the same repositories, cdxgen found 12–21% with 9–12% of its entries correct, and ai-bom found 2–29%.

Read these figures with care:

- **Recall varies a lot between repositories** (31% to 83% across the tests, including an earlier one). `dspy`, full of notebooks and a vendored library, is the lowest. After fixing what each test showed, those repositories score 88% to 100%, but they are no longer unseen, so those scores say nothing about new code. `crewAI-examples` has only 10 models, so one miss is 10 points. Expect to miss some models, most often unusual names and names chosen at run time.
- The answer keys were made by an AI agent and **have not been checked by a person**.
- The tool was improved after each test, so these are not figures for the current version; later repositories are the better guide.
- In a check of 23 risk warnings on `mem0`, 18 were correct and 5 were wrong. The cause (names in a classification set) was fixed afterwards, and the fix has not been tested on a new repository.

The benchmark and keys are in [`benchmark/`](../benchmark).
