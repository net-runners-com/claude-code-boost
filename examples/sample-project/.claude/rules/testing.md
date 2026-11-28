---
paths:
  - "src/**/*.js"
  - "test/**/*.js"
---
- `src/` の関数を追加・変更したら、対応する `test/<name>.test.js` を同じ変更に含める。
- テストは `node:test` と `node:assert/strict` を使う。外部のテストライブラリは足さない。
