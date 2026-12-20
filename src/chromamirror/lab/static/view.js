// Keep the controls and fabric surfaces alive across updates. Only the choice
// row changes shape during a visit. QR bitmaps depend on stock, never a visitor.
const View = (() => {
  'use strict';
  const el=id=>document.getElementById(id);
  const op=id=>document.querySelector('[data-op="'+id+'"]');
  const name=k=>FABRICS[k].name;
  const base=k=>FABRICS[k].colors[2];
  const label=k=>FABRICS[k]?k+'  '+name(k):k==='tie'?'Both equally':'Skipped';
  const rgb=values=>'rgb('+values.join(',')+')';
  function text(node,value){
    if(typeof node==='string')node=el(node);
    if(node.textContent!==value)node.textContent=value;
  }
  function show(node,visible){
    if(typeof node==='string')node=el(node);
    if(node.hidden===!!visible)node.hidden=!visible;
  }
  function pressed(id,active){
    const node=op(id);
    if(node.getAttribute('aria-pressed')!==String(active))node.setAttribute('aria-pressed',active);
  }
  function make(parent,type,content){
    const n=document.createElement(type);
    if(content)n.textContent=content;
    parent.appendChild(n);
    return n;
  }
  function button(parent,id,caption,style=''){
    const b=make(parent,'button',caption);
    b.dataset.op=id;b.className=style;
    return b;
  }
  function paint(element,value){
    const node=el(element);
    if(node.style.getPropertyValue('--color')!==value)node.style.setProperty('--color',value);
  }
  const sliders=new Map();
  function range(parent,id,title,low,high,color){
    const group=make(el(parent),'label',title);
    const value=make(group,'output'), input=make(group,'input');
    input.type='range';input.min=low;input.max=high;input.dataset.op=id;
    input.setAttribute('aria-label',title);
    input.style.setProperty('--track',color);
    sliders.set(id,{input,value});
  }
  function setSlider(id,v){
    const {input,value}=sliders.get(id);
    if(+input.value!==v)input.value=v;
    text(value,v+'%');
    if(input.getAttribute('aria-valuetext')!==v+'%')input.setAttribute('aria-valuetext',v+'%');
  }
  function mount(){
    range('light-sliders','exposure','Exposure',35,190,'#006958');
    range('light-sliders','warmth','Lamp warmth',0,100,'#bd6d12');
    range('calibrate','lamp','Lamp warmth',0,100,'#bd6d12');
    ['Red','Green','Blue'].forEach((c,i)=>range('calibrate','gain/'+i,c+' gain',65,165,['#b54537','#218365','#396ab9'][i]));
    for(const title of ['Target','Under lamp','Corrected']){
      const cell=make(el('patches'),'div');
      make(cell,'small',title);make(cell,'b');make(cell,'output');
    }
    for(const t of Lab.tags){
      const b=button(el('inventory'),'stock/'+t);
      make(b,'i').style.background=base(t);
      make(b,'span',label(t));
    }
    for(const [k,v] of Object.entries(CM.model))button(el('conditions'),'condition/'+k,v.label);
    for(let i=0;i<3;i++){make(el('legend'),'span');make(el('sensor'),'span')}
    for(let i=0;i<5;i++)make(el('palette'),'div');
    make(el('pair-key'),'span');make(el('pair-key'),'span');
  }

  function challenge({game:g,details,s}){
    const data=Toy.camera(g.tag,g.exposure,g.light,g.fix);
    const ok=g.tag===data.id,plain=g.exposure===100&&!g.light&&!g.fix;
    paint('known',base(g.tag));paint('seen',rgb(data.rgb));
    text('actual',label(g.tag));text('prediction',label(data.id));
    text('guess-label',g.fix?'AI after correction':'AI prediction');
    el('prediction').classList.toggle('wrong',!ok);
    text('confidence',(data.score>.99995?'>99.99':(100*data.score).toFixed(2))+'%');
    text('fix-label',g.fix?'Undo correction':'Use gray card');
    pressed('fix',g.fix);
    let cue,action;
    if(data.clipped){
      cue=g.fix?'The card can’t restore clipped color. Choose Neutral to start fresh.':'The sensor hit its limit of 255. Can the gray card still fix it?';
      action=g.fix?'preset/normal':'fix';
    }else if(!ok){
      cue=g.fix?'Still a mismatch. Try Neutral to get a new reading.':data.score>.9?'A high score, but the wrong fabric. Try the gray card.':'The fabric stayed the same. Try the gray card to correct the label.';
      action=g.fix?'preset/normal':'fix';
    }else if(g.fix){
      cue='The label matches. Try Overexpose to see where the fix breaks.';
      action='preset/clip';
    }else if(plain&&g.stage===4){
      cue='Challenge complete! Now compare the two fabrics yourself.';
      action='compare';
    }else if(plain){
      cue='Keep '+name(g.tag)+' in place. Try Dim and watch the AI’s prediction.';
      action='preset/dim';
    }else{
      cue='The label still matches. Try a stronger light change.';
      action='preset/clip';
    }
    text('cue',cue);
    for(const [k,v] of [['dim',65],['normal',100],['clip',190]])pressed('preset/'+k,g.exposure===v&&!g.light);
    for(const id of ['preset/dim','preset/normal','preset/clip','fix','compare'])op(id).classList.toggle('primary',action===id);
    text('compare-label',s.phase!=='first'?'Resume Fabric Lab':g.tag==='P2'&&s.stock.includes('A1')&&s.stock.includes('P2')?'Compare the pair':'Try Fabric Lab');
    show('engineering',details);
    op('details').setAttribute('aria-expanded',String(details));
    text('details-label',details?'Hide sliders':'RGB & sliders');
    if(!details)return;
    setSlider('exposure',g.exposure);setSlider('warmth',g.light);
    const readings=[['Sensor',data.raw],['Gray card',data.reference],['AI input',data.rgb]];
    readings.forEach(([k,v],i)=>text(el('sensor').children[i],k+'  '+v.join(' · ')));
    text('explain',data.clipped?'Several light levels can all read 255. No calculation can tell which one was there.':
      g.fix?'Each channel is scaled by 160 ÷ its gray-card reading. The network itself never changes.':
      'The network trained on simulated RGB near eight neutral colors. A high score can still be wrong.');
  }

  const codes=new Map();
  function palette(k){
    text('palette-name',FABRICS[k].season+'-inspired palette');
    FABRICS[k].colors.forEach((c,i)=>{
      const tile=el('palette').children[i];
      tile.style.borderColor=c;text(tile,c);
    });
    if(!codes.has(k)){
      const canvas=document.createElement('canvas');canvas.width=canvas.height=225;
      const ctx=canvas.getContext('2d');
      ctx.fillStyle='white';ctx.fillRect(0,0,225,225);ctx.fillStyle='black';
      FABRICS[k].qr.forEach((row,y)=>{
        for(let x=0;x<row.length;x++)if(row[x]==='1')ctx.fillRect(20+x*5,20+y*5,5,5);
      });
      codes.set(k,canvas);
    }
    el('qr').getContext('2d').drawImage(codes.get(k),0,0);
  }
  function fabric(s){
    const {id,warm}=CM.now(s),p=s.phase;
    const [a,b]=s.pair;
    const done=p==='result';
    show('round',!done);show('result',done);
    if(done){
      const valid=!!FABRICS[s.last];
      text('fabric-title',valid&&FABRICS[s.first]?(s.last===s.first?'You kept your pick.':'You changed your pick.'):'Two lights, two choices.');
      text('fabric-cue',valid?'Your second pick inspired this palette. Light and viewing order can both affect preference.':'Your taste is personal. Light and viewing order can both affect preference.');
      text('choice-a',label(s.first));text('choice-b',label(s.last));
      show('personal',valid);show('save',valid);show('no-choice',!valid);
      if(valid)palette(s.last);
      return;
    }
    const blue=v=>CM.rgb(base(b),v)[2];
    const prompt={
      first:['Can light change your pick?','Remember '+name(a)+'. Next you’ll see '+name(b)+' under the same light.'],
      vote1:['Which fabric do you prefer?','Both fabrics were under neutral light. Choose one, call a tie or skip.'],
      predict:['What happens to blue?','Hold '+name(b)+' still. Predict how its blue reading will change under warmer light.'],
      second:[(s.guess==='down'?'You got it! ':'')+'Blue fell from '+blue(0)+' to '+blue(100)+'.','Only the light changed. This simulated warm lamp reduces the blue signal by 26%.'],
      vote2:['Which do you prefer now?','You’ve seen both fabrics under warm light. The number keys still mean the same fabrics.']
    }[p];
    text('fabric-title',prompt[0]);text('fabric-cue',prompt[1]);
    paint('strip',rgb(CM.rgb(base(id),warm?100:0)));
    text('in-view',label(id));text('lamp-label',warm?'Warm light':'Neutral light');
    const voting=p==='vote1'||p==='vote2';
    show('pair-key',!voting);
    s.pair.forEach((k,i)=>{
      const slot=el('pair-key').children[i];
      text(slot,(i+1)+'　'+label(k)+(k===id?'  ·  In view':''));
      slot.classList.toggle('active',k===id);
    });
    const choices=el('choices');
    choices.replaceChildren();
    if(voting){
      [...s.pair,'tie','skip'].forEach((k,i)=>button(choices,'vote/'+k,(i+1)+'　'+(k==='skip'?'Skip':label(k)),'outlined'));
    }else if(p==='predict'){
      ['up','down','same','skip'].forEach((k,i)=>button(choices,'guess/'+k,(i+1)+'　'+['Goes up','Goes down','Stays the same','Skip'][i],'outlined'));
    }else button(choices,'next','Next fabric  →','primary');
  }

  function balance({s,hint}){
    const {source,corrected,error,solved}=CM.reading(s);
    [[160,160,160],source,corrected].forEach((v,i)=>{
      const cell=el('patches').children[i];
      cell.children[1].style.backgroundColor=rgb(v);text(cell.lastElementChild,v.join('  '));
    });
    setSlider('lamp',s.light);
    s.gains.forEach((v,i)=>setSlider('gain/'+i,v));
    const worst=corrected.findIndex(v=>Math.abs(v-160)===error);
    const help=(corrected[worst]>160?'Lower ':'Raise ')+['red','green','blue'][worst]+' gain to bring that channel closer to 160.';
    text('feedback',solved?'Calibration complete! All three channels are near 160 under warm light.':
      s.light<75?'Bring the warm light back to 75% or higher.':
      hint?'160 ÷ measured value × 100. Try '+source.map(v=>Math.round(16000/v)+'%').join(' / ')+'.':help);
    show(op('goto/model'),solved);show(op('hint'),!solved);
    text(op('hint'),hint?'Hide hint':'Show a hint');
  }

  function report({s,usable,bet}){
    const k=s.condition, row=CM.model[k];
    for(const key of Object.keys(CM.model))pressed('condition/'+key,key===k);
    show('forecast',!bet);show('outcomes',!!bet);
    if(!bet)return;
    const n=usable?565-row.rejected:565;
    const score=total=>(row.same/total*100).toFixed(1)+'%';
    text('fraction',row.same+' of '+n+' kept the same pair ('+score(n)+')');
    [row.same,row.changed,row.rejected].forEach((v,i)=>{
      el('bars').children[i].style.width=(usable&&i===2?0:v/n*100)+'%';
      text(el('legend').children[i],v+' '+['same pair','changed pair',usable?'excluded':'rejected'][i]);
    });
    const lead=bet==='skip'?'':(bet==='yes')===(row.same>=509)?'You called it. ':'A surprise! ';
    text('interpret',usable?'Excluding rejected repeats raises the rate. Counting all 565 gives '+score(565)+'.':
      lead+(row.rejected?'What happens if you exclude the '+row.rejected+' rejected repeats?':
       'All 565 repeats were usable. The goal is at least 509 matching pairs.'));
    show(op('subset'),!!row.rejected);
    text(op('subset'),usable?'Count all 565':'Count usable only');
  }
  function setup({draft}){
    for(const t of Lab.tags)pressed('stock/'+t,draft.includes(t));
    show(op('apply'),draft.length>=2);show('minimum',draft.length<2);
  }
  let lastTab;
  function render(lab,id){
    const tab=lab.s.tab;
    if(lastTab!==tab){
      for(const section of el('figure').children){
        show(section,section.id===tab);
        pressed('tab/'+section.id,section.id===tab);
      }
      if(lastTab)el(lastTab).classList.remove('enter');
      if(lastTab)el(tab).classList.add('enter');
      lastTab=tab;
    }
    if(tab==='model')challenge(lab);
    if(tab==='balance')balance(lab);
    if(tab==='mirror')fabric(lab.s);
    if(tab==='report')report(lab);
    if(tab==='setup')setup(lab);
    if(id==='next'||id?.startsWith('guess/'))animate(el('strip'));
    if(id==='fix'||id?.startsWith('preset/'))animate(el('seen'));
  }
  function animate(node){
    if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    node.getAnimations().forEach(a=>a.cancel());
    node.animate([{opacity:.78,transform:'translateY(3px)'},{opacity:1,transform:'none'}],{duration:155,easing:'ease-out'});
  }
  function clear(){
    for(const id of ['choice-a','choice-b','palette-name','fabric-cue','fabric-title','in-view','feedback','fraction','interpret'])text(id,'');
    for(const id of ['palette','sensor','pair-key','legend'])for(const n of el(id).children)text(n,'');
    for(const n of el('patches').children){n.children[1].style.backgroundColor='';text(n.lastElementChild,'')}
    el('strip').style.removeProperty('--color');
    el('choices').replaceChildren();
    el('qr').getContext('2d').clearRect(0,0,225,225);
    for(const n of el('palette').children)n.style.borderColor='';
    for(const slider of sliders.values()){slider.input.value=100;slider.input.removeAttribute('aria-valuetext');text(slider.value,'')}
    show('result',false);
  }
  return {mount,render,clear};
})();
