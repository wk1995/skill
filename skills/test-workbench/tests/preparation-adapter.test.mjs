// Disposable reference adapter for the project integration guide.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';

const fixture={
  repository:'fixture/workbench',plan:'p',planRevision:4,revision:12,
  targets:{one:{base:'base-one',head:'head-one'},two:{base:'base-two',head:'head-two'}},
  rounds:{
    a:{target:'one',source:'tested-a',revision:8,failed:['A','B','C'],unfinished:['D']},
    older:{target:'one',source:'tested-older',revision:6,failed:['E'],unfinished:[]},
    b:{target:'two',source:'tested-b',revision:11,failed:[],unfinished:['F']}
  }
};

function prepare(snapshot,{target,selectedRound,choice={mode:'auto'},historical=false,scope='focused'}){
  if(!snapshot)throw new Error('Archived snapshot is unavailable');
  const text=value=>typeof value==='string'&&value.trim().length>0;
  const revision=value=>Number.isSafeInteger(value)&&value>=0;
  const candidates=value=>Array.isArray(value)&&value.every(text);
  if(!text(snapshot.repository)||!text(snapshot.plan)||!revision(snapshot.revision)||!revision(snapshot.planRevision))
    throw new Error('Workspace or plan revision is unavailable');
  if(!['auto','round','pr-base'].includes(choice?.mode))throw new Error('Unknown baseline mode');
  const comparison=text(target)&&Object.hasOwn(snapshot.targets,target)?snapshot.targets[target]:null;
  if(!text(comparison?.base)||!text(comparison?.head))throw new Error('Target PR is unavailable in this snapshot');
  const lookup=id=>text(id)&&Object.hasOwn(snapshot.rounds,id)?snapshot.rounds[id]:null;
  const roundId=choice.mode==='round'?choice.id:
    choice.mode==='auto'&&lookup(selectedRound)?.target===target?selectedRound:null;
  const round=lookup(roundId);
  if(choice.mode==='round'&&round?.target!==target)throw new Error('Choose a compatible round');
  if(round&&(!text(round.source)||!revision(round.revision)||!candidates(round.failed)||!candidates(round.unfinished)))
    throw new Error('Saved baseline is unavailable');
  const response={
    repository:snapshot.repository,plan:snapshot.plan,planRevision:snapshot.planRevision,revision:snapshot.revision,
    target,base:comparison.base,head:comparison.head,mode:choice.mode,baselineRound:roundId,
    baselineSource:round?.source??comparison.base,baselineRevision:round?.revision??null,
    failed:[...(round?.failed??[])],unfinished:[...(round?.unfinished??[])],historical,scope
  };
  return {...response,previewId:createHash('sha256').update(JSON.stringify(response)).digest('hex')};
}

function fixtureAdapter(live, archived, registerTool){
  let view={target:'one',selectedRound:'a'},open=false;
  const api=request=>prepare(request.historical?archived():live(),request);
  const prepareFromView=(overrides={})=>api({...view,...overrides});
  registerTool?.('prepare_next_round',prepareFromView);
  return {
    api,
    setView(context){view=context;},
    openDialog(){open=true;},
    closeDialog(){open=false;},
    dialog(overrides){assert(open);return prepareFromView(overrides);},
    confirm(previous,request){
      if(previous.historical)throw new Error('Historical preview is read-only');
      const latest=prepareFromView(request);
      if(previous.previewId!==latest.previewId)throw new Error('Preview is stale');
      return latest;
    }
  };
}

test('dialog, API and registered tool share target, candidates and preview inside or outside the dialog',()=>{
  const live=structuredClone(fixture),before=structuredClone(live),registry=new Map();
  const adapter=fixtureAdapter(()=>live,()=>null,registry.set.bind(registry));
  const tool=registry.get('prepare_next_round'),outside=tool();
  assert.deepEqual(outside.failed,['A','B','C']);
  assert.deepEqual(outside.unfinished,['D']);
  assert.equal(outside.baselineSource,'tested-a');
  adapter.openDialog();
  assert.deepEqual(adapter.dialog(),outside);
  assert.deepEqual(tool(),outside);
  assert.deepEqual(adapter.api({target:'one',selectedRound:'a'}),outside);
  const override={choice:{mode:'round',id:'older'}};
  assert.deepEqual(adapter.dialog(override),tool(override));
  assert.equal(tool(override).baselineSource,'tested-older');
  assert.equal(adapter.confirm(tool(override),override).previewId,tool(override).previewId);
  adapter.closeDialog();
  assert.deepEqual(tool(),outside);
  adapter.setView({target:'two',selectedRound:'a'});
  assert.equal(tool().baselineSource,'base-two');
  assert.equal(tool().baselineRound,null);
  assert.deepEqual(tool().failed,[]);
  assert.throws(()=>tool(override),/compatible/);
  const base=tool({choice:{mode:'pr-base'},selectedRound:'b'});
  assert.equal(base.baselineRound,null);
  assert.equal(base.baselineSource,'base-two');
  assert.deepEqual(base.unfinished,[]);
  assert.deepEqual(live,before);
});

test('confirmation rejects target, baseline, saved revision and historical changes without persisting',()=>{
  let live=structuredClone(fixture),archive=structuredClone(fixture);
  archive.revision=8;
  archive.rounds.a.failed=['historic-A'];
  const registry=new Map(),adapter=fixtureAdapter(()=>live,()=>archive,registry.set.bind(registry));
  const tool=registry.get('prepare_next_round'),initial=tool();
  for(const change of [
    data=>{data.targets.one.head='new-head';},
    data=>{data.rounds.a.source='new-tested-source';},
    data=>{data.rounds.a.revision++;},
    data=>{data.rounds.a.failed.push('new-failure');},
    data=>{data.revision++;},
    data=>{data.planRevision++;}
  ]){
    live=structuredClone(fixture);
    change(live);
    const before=structuredClone(live);
    assert.throws(()=>adapter.confirm(initial),/stale/);
    assert.deepEqual(live,before);
  }
  const historical=tool({historical:true});
  assert.deepEqual(historical.failed,['historic-A']);
  assert.equal(historical.revision,8);
  assert.throws(()=>adapter.confirm(historical),/read-only/);
  archive=null;
  assert.throws(()=>tool({historical:true}),/snapshot is unavailable/);
  const withoutRegistry=fixtureAdapter(()=>live,()=>null);
  withoutRegistry.openDialog();
  assert.equal(withoutRegistry.dialog().baselineRound,'a');
});

test('every preparation entry rejects unverifiable inputs and isolates candidates from the snapshot',()=>{
  const live=structuredClone(fixture),registry=new Map();
  const adapter=fixtureAdapter(()=>live,()=>live,registry.set.bind(registry));
  adapter.openDialog();
  const tool=registry.get('prepare_next_round');
  const request={target:'one',selectedRound:'a',choice:{mode:'round',id:'a'}};
  const preview=tool(request);
  for(const entry of [adapter.dialog,adapter.api,tool,request=>adapter.confirm(preview,request)]){
    const before=structuredClone(live),result=entry(request);
    result.failed.push('unexpected');
    result.unfinished.length=0;
    assert.deepEqual(live,before);
    assert.throws(()=>entry({...request,target:'toString'}),/unavailable/);
    assert.throws(()=>entry({...request,choice:{mode:'unknown'}}),/mode/);
    for(const [obj,key] of [[live.targets.one,'base'],[live.targets.one,'head'],[live,'revision'],[live,'planRevision'],
      [live.rounds.a,'revision'],[live.rounds.a,'source'],[live.rounds.a,'failed'],[live.rounds.a,'unfinished']]){
      const saved=obj[key];
      delete obj[key];
      const incomplete=structuredClone(live);
      assert.throws(()=>entry(request),/unavailable/);
      assert.deepEqual(live,incomplete);
      obj[key]=saved;
    }
    assert.deepEqual(entry(request),preview);
  }
  delete live.rounds.a.revision;
  assert.throws(()=>tool(),/unavailable/);
  assert.throws(()=>tool({historical:true}),/unavailable/);
  assert.equal(tool({choice:{mode:'pr-base'}}).baselineRound,null);
});
