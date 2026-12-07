# Third party data

`src/aimanifest/core/known_models.json` holds model names, built by `tools/update_models.py` from:

| Source | Level | License |
|---|---|---|
| [openai-python](https://github.com/openai/openai-python) | official | Apache-2.0 |
| [anthropic-sdk-python](https://github.com/anthropics/anthropic-sdk-python) | official | Apache-2.0 |
| [Gemini API models page](https://ai.google.dev/gemini-api/docs/models) | official | Not confirmed; only model names are taken |
| [Voyage AI embeddings page](https://docs.voyageai.com/docs/embeddings) | official | Not confirmed; only model names are taken |
| [models.dev](https://github.com/sst/models.dev) | community | MIT, Copyright (c) 2025 models.dev |
| [LiteLLM](https://github.com/BerriAI/litellm) | community | MIT, Copyright (c) 2023 Berri AI |

`src/aimanifest/checks/retirements.json` holds retirement dates taken from the OpenAI, Anthropic and Google
Gemini API deprecation pages; the addresses are recorded in the file.

## MIT license (models.dev and LiteLLM)

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without
limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the
Software, and to permit persons to whom the Software is furnished to do so, subject to the following
conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions
of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
