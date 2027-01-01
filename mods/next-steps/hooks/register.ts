import type { Register } from 'claude-code'

// Subordinate resource: LeQutis owns the data. The ledger is a plain append-only
// JSONL beside FAILED_HYPOTHESES.jsonl; no canonical schema change, no GitHub dependency.
const LEDGER = 'knowledge/NEXT_STEPS_LEDGER.jsonl'
const STATE_FILES = ['BUILD_STATE.md', 'lequtis-os/BUILD_STATE.md']
const OUTCOMES = ['acted', 'skipped', 'deferred'] as const
type Outcome = (typeof OUTCOMES)[number]
type Entry = { ts: string; title: string; theme: string; effort?: string; outcome: Outcome }

const BASE = `# Next steps (mod)
End EVERY reply with a final section titled "🚀 Next steps":
- Exactly three suggestions, one line each, ordered by impact.
- High-impact and strategic: tie each to the user's bigger goals (LeQutis OS, ESP32/LED projects, interior-architecture business, learning to code), not tiny tasks.
- Tag each with a theme (build|hardware|business|learning|ops), an effort (S/M/L) and the single concrete first action.
- At least one is a "challenge" option: a better or bolder idea than what was asked.
- Skip the section only for one-word acknowledgements or mid-task turns.
- When the user's message picks, rejects or postpones the previous Next steps ("all three", "2", "skip", "later"), call mcp__next-steps__log once, before replying, with one item per suggestion and its outcome.`

const parse = (raw: string): Entry[] =>
  raw.split('\n').flatMap(l => { try { return l.trim() ? [JSON.parse(l) as Entry] : [] } catch { return [] } })

const learned = (rows: Entry[]): string => {
  if (rows.length === 0) return ''
  const by: Record<string, { acted: number; skipped: number; deferred: number }> = {}
  for (const r of rows) (by[r.theme] ??= { acted: 0, skipped: 0, deferred: 0 })[r.outcome]++
  const lines = Object.entries(by).map(([t, c]) => `${t}: acted ${c.acted}, skipped ${c.skipped}, deferred ${c.deferred}`)
  const recent = rows.slice(-5).map(r => `${r.outcome}: ${r.title}`)
  return `\n\n## What the user has acted on (ledger)\n${lines.join('\n')}\nRecent: ${recent.join(' | ')}\nFavour themes with a high acted rate and avoid repeating skipped ideas, but keep one challenge option.`
}

export const register: Register = on => {
  on('prompt.compose', async ($, e, next) => {
    const r = await next(e)
    let text = BASE
    for (const f of STATE_FILES) {
      try {
        const md = await $.fs.read(f)
        const head = md.split('\n').slice(0, 20).join('\n').slice(0, 1200)
        text += `\n\n## Where LeQutis stands (${f})\n${head}\nUse this so suggestions follow the real build state and its operator-gated next milestone.`
        break
      } catch { /* not in a LeQutis checkout */ }
    }
    try { text += learned(parse(await $.fs.read(LEDGER))) } catch { /* no ledger yet */ }
    return { sections: [...r.sections, { id: 'next-steps:suggest', text, scope: 'session' }] }
  })

  on('session.start', async ($, e, next) => {
    await $.tool.register({
      name: 'log',
      title: 'Log next-steps outcome',
      isDeferred: false,
      description: 'Record what the user did with the previous "Next steps": one item per suggestion with outcome acted, skipped or deferred. Appends to knowledge/NEXT_STEPS_LEDGER.jsonl.',
      inputSchema: {
        type: 'object',
        required: ['items'],
        properties: {
          items: {
            type: 'array',
            items: {
              type: 'object',
              required: ['title', 'theme', 'outcome'],
              properties: {
                title: { type: 'string' },
                theme: { type: 'string', description: 'build|hardware|business|learning|ops' },
                effort: { type: 'string', enum: ['S', 'M', 'L'] },
                outcome: { type: 'string', enum: [...OUTCOMES] },
              },
            },
          },
        },
      },
    })
    return next(e)
  })

  on('tool.run', { tool: 'mcp__next-steps__log' }, async ($, e) => {
    const items = ((e as { items?: Partial<Entry>[] }).items ?? []).filter(
      i => i.title && i.theme && OUTCOMES.includes(i.outcome as Outcome),
    )
    if (items.length === 0) return { deny: 'next-steps: nothing valid to log' }
    let prior = ''
    try { prior = await $.fs.read(LEDGER) } catch { /* first entry */ }
    const ts = new Date().toISOString()
    const added = items.map(i => JSON.stringify({ ts, title: i.title, theme: i.theme, effort: i.effort, outcome: i.outcome })).join('\n')
    await $.fs.write(LEDGER, prior + (prior && !prior.endsWith('\n') ? '\n' : '') + added + '\n')
    return { result: `logged ${items.length}` }
  }).catch(() => ({ deny: 'next-steps: could not write the ledger' }))
}
