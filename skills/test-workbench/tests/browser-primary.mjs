// Optional real-browser integration runner. All Issues are fake; all Git data is disposable.
import {createRequire} from 'node:module';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import assert from 'node:assert/strict';
import {FileSource,command} from '../scripts/workspace-sources.mjs';
import {createWorkbenchServer} from '../scripts/workbench-server.mjs';
import {FakeGitHub} from './fake-github.mjs';
const {chromium}=createRequire(import.meta.url)(process.env.TESTFLOW_PLAYWRIGHT_MODULE??'playwright');
const root=await fs.mkdtemp(path.join(os.tmpdir(),'testflow-browser-'));
const browser=await chromium.launch({headless:true,...(process.env.TESTFLOW_CHROME?{executablePath:process.env.TESTFLOW_CHROME}:{})});
const apps=[];let failure=false;
async function until(check){for(let i=0;i<300;i++){if(await check())return;await new Promise(r=>setTimeout(r,20));}throw new Error('Timed out');}
try{
 await command('git',['init','-q','-b','main',root]);for(const [key,value] of [['user.name','Fixture'],['user.email','fixture@example.invalid'],['commit.gpgsign','false'],['core.hooksPath',os.devnull]])await command('git',['-C',root,'config',key,value]);await fs.writeFile(path.join(root,'README.md'),'Isolated fixture\n');await command('git',['-C',root,'add','README.md']);await command('git',['-C',root,'commit','-qm','Fixture']);
 const api=new FakeGitHub(),github=api.source();await github.preflight();const files=new FileSource({repoRoot:root});
 for(const [mode,source] of [['github-issues',github],['repository-files',files]]){
  const app=await createWorkbenchServer({source});apps.push(app);const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[];page.on('pageerror',e=>errors.push(e.message));await page.goto(app.url);
  await page.locator('#initialize-source').waitFor({state:'visible'});assert((await page.locator('#source-status').textContent()).includes(mode==='github-issues'?'GitHub Issues':'仓库文件'));
  await page.locator('#initialize-source').click();await until(async()=>(await source.read()).info.initialized);
  if(mode==='repository-files'){
    await page.waitForFunction(()=>document.documentElement.dataset.busy==='false');
    assert(await page.locator('#commit-source').isEnabled(),'Initialization leaves pending files to commit');
    await page.locator('#commit-source').click();
    await page.waitForFunction(()=>document.documentElement.dataset.busy==='false');
    assert(!(await source.read()).info.dirty);
    assert(await page.locator('#commit-source').isDisabled(),'A clean workspace must disable commit');
  }
  const plan={id:'fixture-plan',revision:0,version:'fixture-version',title:'Disposable adapter acceptance',source:'fixture-sha',build:'',pr:'',cases:[{id:'S',title:'Smoke fixture',priority:'P0',types:['smoke'],preconditions:'Fixture only',steps:'Execute fixture',expected:'Observe fixture'}]};
  await page.locator('#json-form').evaluate(form=>form.parentElement.open=true);await page.locator('#json-form textarea').fill(JSON.stringify(plan));await page.locator('#json-form button').click();await page.locator('#detail h2').filter({hasText:'Smoke fixture'}).waitFor();
  if(mode==='repository-files'){
    await page.waitForFunction(()=>document.documentElement.dataset.busy==='false');
    assert(await page.locator('#commit-source').isEnabled(),'Saving a plan must re-enable commit');
  }
  await page.locator('#cases-view').click();await page.locator('#round-form').evaluate(form=>form.parentElement.open=true);await page.locator('#round-form [name=name]').fill('Fixture round');await page.locator('#round-form [name=cases]').fill('S');await page.locator('#preview-round').click();await page.locator('#round-form [name=confirmed]').check();await page.locator('#round-form button[type=submit]').click();await page.locator('#observation-form').waitFor();
  await page.locator('#environment-form').evaluate(form=>form.parentElement.open=true);await page.locator('#environment-form [name=label]').fill('Fixture browser');await page.locator('#environment-form [name=configuration]').fill('Disposable browser; no real device');await page.locator('#environment-form button').click();await until(async()=>(await source.read()).state.environments.length===1);
  await page.getByRole('button',{name:'加入本轮',exact:true}).click();await until(async()=>(await source.read()).state.rounds[0].environments.length===1);
  for(const name of ['标记就绪','开始本轮']){await page.locator('#workflow-form [name=actor]').fill('Fixture tester');await page.locator('#workflow-form').getByRole('button',{name,exact:true}).click();await until(async()=>(await source.read()).state.rounds[0].workflow.events.length===(name==='标记就绪'?1:2));}
  await page.locator('#observation-form [name=tester]').fill('Fixture tester');await page.locator('#start-execution').click();await until(async()=>(await source.read()).state.rounds[0].workflow.events.length===3);
  await page.locator('#observation-form [name=status]').selectOption('failed');await page.locator('#observation-form [name=notes]').fill('Observed fixture failure');await page.locator('#observation-form [name=issues]').fill('https://github.com/fixture/project/issues/12');await page.locator('#observation-form .primary').click();await until(async()=>(await source.read()).state.rounds[0].observations.length===1);
  await page.locator('#workflow-form [name=actor]').fill('Fixture tester');await page.locator('#workflow-form').getByRole('button',{name:'结束本轮',exact:true}).click();await until(async()=>(await source.read()).state.rounds[0].workflow.events.length===5);
  await page.locator('#summary-view').click();await page.locator('#test-conclusion h2').filter({hasText:'未通过'}).waitFor();await page.reload();await page.locator('#test-conclusion h2').filter({hasText:'未通过'}).waitFor();assert((await page.locator('#test-conclusion').textContent()).includes('失败 1'));
  await page.locator('#records-view').click();assert.equal(await page.locator('#observation-form').count(),0);
  await page.locator('.record a').filter({hasText:'issues/12'}).waitFor();
  assert.equal(await page.locator('.record a').first().getAttribute('href'),'https://github.com/fixture/project/issues/12');
  await page.locator('.issue-link-form').evaluate(form=>form.parentElement.open=true);await page.locator('.issue-link-form [name=actor]').fill('Fixture reviewer');const associationBefore=(await source.read()).state;await page.locator('.issue-link-form [name=issues]').fill('javascript:invalid');await page.locator('.issue-link-form button').click();await page.locator('#message.error').waitFor();assert.deepEqual((await source.read()).state,associationBefore);assert.equal(await page.locator('.issue-link-form [name=issues]').inputValue(),'javascript:invalid');await page.locator('.issue-link-form [name=issues]').fill('https://github.com/fixture/project/issues/13');await page.locator('.issue-link-form button').click();await until(async()=>(await source.read()).state.rounds[0].issueLinks.length===2);await page.reload();await page.locator('.record a').filter({hasText:'issues/13'}).waitFor();
  await page.locator('#summary-view').click();assert((await page.locator('#test-conclusion').textContent()).includes('issues/13'));await page.locator('#records-view').click();
  await page.locator('.annotation-form').evaluate(form=>form.closest('details').open=true);await page.locator('.annotation-form [name=author]').fill('Fixture reviewer');await page.locator('.annotation-form [name=body]').fill('Check fixture evidence');await page.locator('.annotation-form .primary').click();await until(async()=>(await source.read()).state.annotations.length===1);
  await page.locator('#cases-view').click();await page.locator('#round').selectOption('');await page.locator('form.editor').evaluate(form=>form.parentElement.open=true);
  const before=(await source.read()).state;api.fail=mode==='github-issues'?(method,route)=>method==='POST'&&route.endsWith('/comments')?'before':null:null;source.beforePublish=async()=>{if(failure)throw new Error('Fixture save rejected');};failure=true;
  await page.locator('form.editor [name=title]').fill('Retained pending fixture edit');await page.locator('form.editor button').click();await page.locator('#message.error').waitFor();assert.equal(await page.locator('form.editor [name=title]').inputValue(),'Retained pending fixture edit');assert.deepEqual((await source.read()).state,before);
  api.fail=null;failure=false;await page.locator('form.editor button').click();await until(async()=>(await source.read()).state.plans[0].cases[0].title==='Retained pending fixture edit');
  if(mode==='repository-files'){
    await page.waitForFunction(()=>document.documentElement.dataset.busy!=='true');await page.locator('form.editor').evaluate(form=>form.parentElement.open=true);
    let release;source.beforePublish=()=>new Promise(resolve=>{release=resolve;});await page.locator('form.editor [name=title]').fill('Delayed fixture edit');await page.locator('form.editor button').click();await until(()=>release);assert.equal(await page.locator('form.editor [name=title]').isDisabled(),true);assert.equal(await page.locator('#round').isDisabled(),true);const selectedRound=(await source.read()).state.rounds[0].id;await page.evaluate(hash=>{location.hash=hash;},`plan=fixture-plan&round=${selectedRound}&case=S`);await page.waitForTimeout(40);assert.equal(await page.locator('form.editor [name=title]').isDisabled(),true);release();source.beforePublish=async()=>{};await until(async()=>(await source.read()).state.plans[0].cases[0].title==='Delayed fixture edit');
    const oldHead=(await source.read()).info.head;await page.locator('#commit-source').click();await until(async()=>(await source.read()).info.head!==oldHead).catch(async error=>{throw new Error(error.message+' | UI: '+await page.locator('#message').textContent());});assert((await files.git(['show','--pretty=format:','--name-only','HEAD'])).includes('conclusions.json'));const pointer=JSON.parse(await files.git(['show','HEAD:testing/testflow/workspace.json']));const report=JSON.parse(await files.git(['show',`HEAD:testing/testflow/snapshots/${pointer.generation}/conclusions.json`]));const records=JSON.parse(await files.git(['show',`HEAD:testing/testflow/snapshots/${pointer.generation}/records.json`]));assert.equal(report.archiveRevision,(await source.read()).state.revision);assert.equal(report.rounds[0].verdict,'failed');assert.equal(records[0].observations[0].status,'failed');assert.equal(records[0].observations[0].evidence,'');assert.equal(records[0].issueLinks.length,2);assert.deepEqual(report.rounds[0].executions[0].issues,['https://github.com/fixture/project/issues/12','https://github.com/fixture/project/issues/13']);}
  else{assert((await page.locator('#source-status').textContent()).includes('GitHub Issues'));assert(api.comments.size>0);}
  if(process.env.TESTFLOW_SCREENSHOTS){await fs.mkdir(process.env.TESTFLOW_SCREENSHOTS,{recursive:true});await page.locator('#round').selectOption((await source.read()).state.rounds[0].id);await page.screenshot({path:path.join(process.env.TESTFLOW_SCREENSHOTS,mode+'.png'),fullPage:true});}
  assert.deepEqual(errors,[]);await page.close();console.log(`PASS ${mode}: explicit initialization, actual UI import/round/env/start/result/annotation writes, failed-save draft retention, refresh, persisted conclusion${mode==='repository-files'?', separate Git commit':''}`);
 }
}finally{await browser.close();for(const app of apps)await app.close();await fs.rm(root,{recursive:true,force:true});}
