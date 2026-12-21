const assert=require('node:assert/strict')
const src=require('node:fs').readFileSync(require('node:path').join(__dirname,'../skills/presenter-studio/browser.js'),'utf8')
const guard=require('node:vm').runInNewContext(src+'\npresenterBrowser')
async function test(){
 for(let run=0;run<5;run++) for(const original of [true,false]){
  let bar=original,max=false,keys=0,closed=false
  const app={
   getAXState:async()=> '1 button (단추) '+(max?'복구':'최대화')+' ID: view_3\n2 text field 주소창 및 검색창 ID: view_1012\n'+(bar?'3 toolbar (도구 모음) 북마크 ID: view_1025\n':'')+'4 document (문서) page\n5 toolbar (도구 모음) 북마크 ID: view_1025',
   click:async i=>{assert.equal(i,1);max=true},
   pressKey:async k=>{assert.equal(k,'Ctrl+Shift+b');keys++;bar=!bar}
  }
  const g=guard(app,44,{listWindows:async()=>closed?[]:[{id:44}]})
  const before=app.getAXState
  app.getAXState=async()=> (await before()).replace('2 text field','7 document (문서) 검색 아이콘 ID: view_1011\n2 text field')
  await g.prepare();await g.verify();assert.equal(bar,false);assert.ok(max)
  const read=app.getAXState
  app.getAXState=async()=> (await read()).replace('주소창 및 검색창 ID: view_1012','focused')
  await assert.rejects(g.verify())
  await g.restore();await g.restore();assert.equal(bar,original);assert.equal(keys,original?2:0)
  closed=true;await assert.rejects(g.verify())
 }
}
test().then(()=>console.log('browser guard OK')).catch(e=>{console.error(e);process.exitCode=1})
