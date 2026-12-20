// Build the full application from the frozen source with the project's esbuild.
const fs = require('node:fs')
const path = require('node:path')
const frontend = path.resolve(__dirname,'../../frontend')
const out = path.resolve(process.env.QA_OUTPUT_DIR,'dist')
const esbuild = require(require.resolve('esbuild',{paths:[frontend]}))
esbuild.buildSync({
  absWorkingDir: frontend,
  entryPoints:['src/main.tsx'],
  bundle:true,format:'esm',jsx:'automatic',minify:true,
  define:{'process.env.NODE_ENV':'"production"'},
  outfile:path.join(out,'main.js'),logLevel:'info'
})
const html = fs.readFileSync(path.join(frontend,'index.html'),'utf8')
fs.writeFileSync(path.join(out,'index.html'),html.replace('</head>','<link rel="stylesheet" href="/main.css"></head>').replace('/src/main.tsx','/main.js'))
