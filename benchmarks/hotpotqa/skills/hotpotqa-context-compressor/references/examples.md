# HotpotQA Compression Examples

## Keep

- Current question and output instruction.
- `[24 Hours on Craigslist] ... made with the approval of Craigslist's founder Craig Newmark`
- `[Craig Newmark] Craig Alexander Newmark is an American internet entrepreneur...`

## Summarize

- Long candidate passages that share only broad category words with the question.
- Tool output listing many candidates after the relevant titles have already been pinned.

## Drop

- Repeated `cat /task/files/candidates.json` output when a selected evidence summary already exists.
- Progress statements like "I will now inspect the candidates" after the inspection result is available.

