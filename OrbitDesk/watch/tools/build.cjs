// Build inside an isolated copy. The SDK creates sibling folders and otherwise
// tries to junction node_modules on Windows. No developer mode is necessary.
const fs = require('node:fs')
const path = require('node:path')
const {spawnSync} = require('node:child_process')
const cwd = path.resolve(__dirname, '..')
const local = path.join(cwd, '.local')
fs.mkdirSync(local, {recursive: true})
const stage = fs.mkdtempSync(path.join(local, 'stage-'))
for(const name of ['src', 'package.json']) {
  fs.cpSync(path.join(cwd, name), path.join(stage, name), {recursive: true})
}
const tool = require.resolve('aiot-toolkit/lib/bin.js', {paths:[cwd]})
const result = spawnSync(process.execPath, [tool, 'build'], {
  cwd: stage, stdio: 'inherit', env: {...process.env, HOME: local, USERPROFILE: local}
})
if(result.status !== 0) throw result.error || new Error('AIoT build failed')
const folder = path.join(stage, 'dist')
const rpk = fs.readdirSync(folder).find(name => name.endsWith('.rpk'))
if(!rpk) throw new Error('AIoT did not create an RPK')
fs.mkdirSync(path.join(cwd,'dist'), {recursive:true})
fs.copyFileSync(path.join(folder,rpk), path.join(cwd,'dist',rpk))
console.log('Built dist/' + rpk)
