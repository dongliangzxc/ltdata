const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
;(async () => {
  const content = JSON.parse(fs.readFileSync(path.join(__dirname, 'content.json'), 'utf8'))
  const { searchSections, renderManualMarkdown } = await import(pathToFileURL(path.join(__dirname, 'manualTools.mjs')))
  for (const query of ['DS4.1','DeepSeek','OpenCode','API Key','not_configured','ready','OpenCode Go','x-opencode-session']) {
    assert(searchSections(content.sections, query).some(s => s.id === 'ai-connection'))
  }
  const text = JSON.stringify(content.sections.find(s => s.id === 'ai-connection'))
  for (const phrase of ['管理员','LLM_ENABLED','OPENCODE_API_KEY','deepseek-v4.1-flash','/api/llm/status','/api/llm/check','计费','不代表已验证','暂无业务页面入口','429','504','重启','/inference/go/openai/v1/chat/completions','Extra Usage','Go 订阅','session_id']) assert(text.includes(phrase), phrase)
  assert.equal(renderManualMarkdown(content), fs.readFileSync(path.resolve(__dirname, '../../../../docs/使用手册.md'),'utf8'))
  console.log('DS4.1 manual configuration, diagnostics, limitations and downloads passed')
})().catch(error => { console.error(error); process.exitCode = 1 })
