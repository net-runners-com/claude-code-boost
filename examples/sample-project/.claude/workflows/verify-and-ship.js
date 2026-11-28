export const meta = {
  name: 'verify-and-ship',
  description: '差分を複数の観点でレビューし、指摘を独立に検証して、確定分だけ返す',
  whenToUse: 'コミット前に、現在の差分をまとめて確認したいとき',
  phases: [{ title: 'Review' }, { title: 'Verify' }],
}
const FINDINGS = { type: 'object', properties: { findings: { type: 'array', items: { type: 'object',
  properties: { file: { type: 'string' }, line: { type: 'number' }, issue: { type: 'string' } },
  required: ['file', 'issue'] } } }, required: ['findings'] }
const VERDICT = { type: 'object', properties: { real: { type: 'boolean' }, reason: { type: 'string' } }, required: ['real'] }
const LENSES = ['correctness（バグ・境界値）', 'tests（テスト不足・壊れたテスト）', 'simplicity（過剰な抽象化・重複）']

const results = await pipeline(
  LENSES,
  (lens) => agent(`git diff HEAD の変更を「${lens}」の観点だけでレビューし、指摘を返す。無ければ空配列。`,
    { label: `review:${lens.split('（')[0]}`, phase: 'Review', schema: FINDINGS }),
  (r, lens) => parallel((r?.findings ?? []).map((f) => () =>
    agent(`次の指摘が本当に問題か、反証を試みて判定する。確信が持てなければ real=false。\n${f.file}:${f.line ?? '?'} ${f.issue}`,
      { label: `verify:${f.file}`, phase: 'Verify', schema: VERDICT })
      .then((v) => ({ ...f, lens, real: !!v?.real, reason: v?.reason })))),
)
return results.flat().filter(Boolean).filter((f) => f.real)
