import { expect, test } from 'claude-code/testing'

test('the build state and the ledger shape the prompt', async ($, on) => {
  const ledger = JSON.stringify({ ts: 't', title: 'Make it permanent', theme: 'ops', outcome: 'acted' }) + '\n'
  on('fs.read', (_, e) =>
    e.path.endsWith('NEXT_STEPS_LEDGER.jsonl') ? { value: ledger } : e.path.endsWith('BUILD_STATE.md') ? { value: '# LeQutis Build State\nMilestone: kernel' } : Promise.reject(new Error('ENOENT')))
  on('tool.register', () => ({ value: { name: 'mcp__next-steps__log' } }))
  on('prompt.compose', () => ({ sections: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const { sections } = await $.prompt.compose({ model: 'm', promptModel: 'm', surfaces: ['terminal'], tools: [], outputStyle: null, traits: [] })
  const text = sections.find(s => s.id === 'next-steps:suggest')?.text ?? ''
  expect(text).toContain('LeQutis Build State')
  expect(text).toContain('ops: acted 1')

})
