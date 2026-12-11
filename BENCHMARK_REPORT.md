# AGENT SMITH BENCHMARK

<!--toc:start-->
- [AGENT SMITH BENCHMARK](#agent-smith-benchmark)
  - [Setup](#setup)
    - [SWEBENCH Setup](#swebench-setup)
    - [MBPP Setup](#mbpp-setup)
  - [Result table](#result-table)
    - [SWEBENCH Result](#swebench-result)
    - [MBPP Result](#mbpp-result)
  - [Provider reliability](#provider-reliability)
    - [SWEBENCH reliability](#swebench-reliability)
    - [MBPP reliability](#mbpp-reliability)
  - [Intermediary metrics](#intermediary-metrics)
    - [SWEBENCH metrics](#swebench-metrics)
    - [MBPP metrics](#mbpp-metrics)
  - [Ablation study](#ablation-study)
  - [Conclusion](#conclusion)
<!--toc:end-->

## Setup

The table bellow present the setup we used to test our Implementation.

### SWEBENCH Setup

To test the SWEBENCH we went with `task-id django__django-13363` as it not only
focus on one problem, It has to be solved by solving two problem.

| Model                                 | Provider   |
| ------------------------------------- | ---------- |
| openai/gpt-oss-20b                    | groq       |
| openai/gpt-oss-120b                   | groq       |
| nvidia/nemotron-3.5-super-vl-120b-a1b | nvidia     |
| nvidia/nemotron-3-ultra-550b-a55b     | nvidia     |
| liquid/lfm-3-1.7b:free                | openrouter |

### MBPP Setup

To test the MBPP we went with a more mathematical problem `task-id 65`

| Model                                 | Provider   |
| ------------------------------------- | ---------- |
| openai/gpt-oss-20b                    | groq       |
| openai/gpt-oss-120b                   | groq       |
| nvidia/nemotron-3.5-super-vl-120b-a1b | nvidia     |
| nvidia/nemotron-3-ultra-550b-a55b     | nvidia     |
| liquid/lfm-3-1.7b:free                | openrouter |

## Result table

The table bellow present the setup we used to test our Implementation.

### SWEBENCH Result

| Model                                 | Pass/Fail | Iterations used | Total input tokens | Total output tokens | Wall-clock time |
| ------------------------------------- | --------- | --------------- | ------------------ | ------------------- | --------------- |
| nvidia/nemotron-3.5-super-vl-120b-a1b | Pass      | 24              | 243021             | 3706                | 92.423          |
| openai/gpt-oss-120b                   | Fail      | 30              | 117789             | 2710                | 354.808         |
| openai/gpt-oss-20b                    | Fail      | 30              | 62358              | 997                 | 245.099         |
| nvidia/nemotron-3-ultra-550b-a55b     | Sometimes | 30              | 346610             | 3026                | 167.913         |
| liquid/lfm-3-1.7b:free                | Fail      | 30              | 225696             | 20304               | 197.864         |

### MBPP Result

| Model                                 | Pass/Fail | Iterations used | Total input tokens | Total output tokens | Wall-clock time |
| ------------------------------------- | --------- | --------------- | ------------------ | ------------------- | --------------- |
| nvidia/nemotron-3.5-super-vl-120b-a1b | Pass      | 3               | 3574               | 1329                | 22.58           |
| openai/gpt-oss-120b                   | Pass      | 2               | 117789             | 2710                | 354.808         |
| openai/gpt-oss-20b                    | Pass      | 3               | 62358              | 997                 | 245.099         |
| liquid/lfm-3-1.7b:free                | Fail      | 10              | 11541              | 10552               | 60.744          |
| nvidia/nemotron-3-ultra-550b-a55b     | False     | 10              | 13578              | 2352                | 65.723          |

## Provider reliability

### SWEBENCH reliability

| Provider   | 11 Tests | Called final answer                                                         | Average request time (ms) | Number of retries                     | Availability |
| ---------- | -------- | --------------------------------------------------------------------------- | ------------------------- | ------------------------------------- | ------------ |
| Nvidia     | 72.7%    | will try to solve the problem but on a little bit difucult task, it strugle | 1715                      | Our Implementation doesn't do retries | 100%         |
| Groq       | 0%       | Never, it only search accross the file for the 30 iterations we gave it     | 600                       | Our Implementation doesn't do retries | two times    |
| openrouter | 0%       | Only search and edit never run and never call final answer                  | 2000                      | Our Implementation doesn't do retries | only once    |

### MBPP reliability

| Provider   | 11 Tests | Average request time (ms) | Number of retries                     | Availability |
| ---------- | -------- | ------------------------- | ------------------------------------- | ------------ |
| Nvidia     | 60%      | 7142                      | Our Implementation doesn't do retries | 100%         |
| Groq       | 90%      | 1070                      | Our Implementation doesn't do retries | 100%         |
| openrouter | 0%       | 5100                      | Our Implementation doesn't do retries | 100%         |

## Intermediary metrics

### SWEBENCH metrics

| Model                                 | Exploration start | Improvement | Finalisation (Number of iterations) |
| ------------------------------------- | ----------------- | ----------- | ----------------------------------- |
| nvidia/nemotron-3.5-super-vl-120b-a1b | 1 - 15            | 16          | 4                                   |
| openai/gpt-oss-120b                   | 1 - 15            | 16          | None                                |
| openai/gpt-oss-20b                    | 1 - 30            | None        | None                                |
| liquid/lfm-3-1.7b:free                | 3 - 5             | None        | None                                |
| nvidia/nemotron-3-ultra-550b-a55b     | 1 - 9             | 10          | None                                |

### MBPP metrics

| Model                                 | Exploration start | Improvement | Finalisation (Number of iterations) |
| ------------------------------------- | ----------------- | ----------- | ----------------------------------- |
| nvidia/nemotron-3.5-super-vl-120b-a1b | 1                 | 1           | 1                                   |
| openai/gpt-oss-20b                    | 1                 | 1           | 1                                   |
| openai/gpt-oss-120b                   | 1                 | 1           | 1                                   |
| liquid/lfm-3-1.7b:free                | 1 - 10            | None        | None                                |
| nvidia/nemotron-3-ultra-550b-a55b     | None              | None        | None                                |

## Ablation study

Our agent greatly improved after changing the system prompt. Here is a comparison.

| Model                                 | Before                                         | Update 1.0                                                                                              | Update 2.0                   |
| ------------------------------------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------------------- | ---------------------------- |
| nvidia/nemotron-3.5-super-vl-120b-a1b | Only explore the repo, never updating anything | Edit the repo but sometimes, when calling final_answer it call it with 'get_patch' instead of get_patch | call final_answer correctlry |

## Conclusion

In conclusion, we found that for our Agent to work correctly, we needed to use the `nvidia/nemotron-3.5-super-vl-120b-a1b`
for swebench task as it will only miss solution a couple of times. We then decided that for the MBPP task we should go with `openai/gpt-oss-120b` as is outperform all those
model in the MBPP task.
