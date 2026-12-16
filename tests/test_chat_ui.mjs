
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
const source=readFileSync(new URL('../web/app.js',import.meta.url),'utf8');
function helper(name,next){
  const start=source.indexOf('function '+name+'(');
  const end=source.indexOf(next,start);
  assert.ok(start>=0&&end>start);
  return runInNewContext(source.slice(start,end)+';'+name);
}
test('stable blocks retained only on append; last two can change',()=>{
  const stable=helper('stableBlockCount','function rememberMarkdown');
  assert.equal(stable(10,true),8);
  assert.equal(stable(1,true),0);
  assert.equal(stable(10,false),0);
});
test('adaptive polling backs off and pauses hidden tabs',()=>{
  const delay=helper('pollDelay','function schedulePoll');
  assert.equal(delay(false,true,0,0),300);
  assert.equal(delay(false,true,4,0),750);
  assert.equal(delay(false,false,0,0),5000);
  assert.ok(delay(false,true,0,3)>delay(false,true,0,1));
  assert.equal(delay(true,true,0,0),20000);
});

test('reading navigation threshold',()=>{
  const near=helper('nearBottom','function smoothInProgress');
  assert.equal(near(1000,700,300),true);
  assert.equal(near(1000,600,300),false);
  assert.equal(near(1000,600,300,110),true);
});
