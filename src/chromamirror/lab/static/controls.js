const Lab = (() => {
  'use strict';
  const tags=Object.freeze(Object.keys(FABRICS));
  const game=()=>({tag:'P2',exposure:100,light:0,fix:false,stage:0});
  function create(){
    const s=CM.create();
    CM.act(s,'stock',['A1','P2',...tags.filter(k=>!['A1','P2'].includes(k))]);
    s.tab='model';
    return {s,game:game(),draft:s.stock.slice(),bet:null,details:false,hint:false,usable:false};
  }
  function activate(lab,id,value){
    const s=lab.s,g=lab.game;
    const [cmd,arg]=id.split('/');
    if(cmd==='compare'&&s.tab==='model'){
      if(s.phase==='first'&&g.tag==='P2'&&s.stock.includes('P2')&&s.stock.includes('A1')){
        s.pair=['A1','P2'];
      }
      return CM.act(s,'tab','mirror');
    }
    if(cmd==='tab'||cmd==='goto'){
      if(arg==='setup')lab.draft=s.stock.slice();
      return CM.act(s,'tab',arg);
    }
    if(cmd==='reset'||cmd==='again'){
      if(!CM.act(s,cmd))return false;
      lab.game=game();lab.draft=s.stock.slice();lab.bet=null;lab.usable=false;lab.hint=false;lab.details=false;
      if(cmd==='reset')s.tab='model';
      return true;
    }
    switch(s.tab){
      case 'model':
        if(cmd==='details'){lab.details=!lab.details;return true;}
        if(cmd==='fix'){
          g.fix=!g.fix;
          if(g.tag==='P2'&&g.light===0&&g.fix){
            if(g.exposure===65)g.stage=Math.max(2,g.stage);
            if(g.exposure===190&&g.stage>=2)g.stage=Math.max(3,g.stage);
          }
          return true;
        }
        if(cmd==='preset'&&['dim','normal','clip'].includes(arg)){
          g.exposure={dim:65,normal:100,clip:190}[arg];g.light=0;g.fix=false;
          if(g.tag==='P2'){
            if(arg==='dim')g.stage=Math.max(1,g.stage);
            if(arg==='normal'&&g.stage===3)g.stage=4;
          }
          return true;
        }
        if(cmd==='newtag'){
          const next=tags[(tags.indexOf(g.tag)+1)%tags.length];
          lab.game=game();lab.game.tag=next;return true;
        }
        if(!Number.isInteger(value))return false;
        if(cmd==='exposure'&&value>=35&&value<=190){g.exposure=value;
          if(g.tag==='P2'&&g.light===0&&value===65&&!g.fix)g.stage=Math.max(1,g.stage);
          return true;}
        if(cmd==='warmth'&&value>=0&&value<=100){g.light=value;return true;}
        return false;
      case 'balance':
        if(cmd==='gain')return CM.act(s,cmd,[Number(arg),value]);
        if(cmd==='lamp')return CM.act(s,'light',value);
        if(cmd==='hint'){lab.hint=!lab.hint;return true;}
        if(cmd==='retry'){lab.hint=false;return CM.act(s,cmd);}
        return false;
      case 'setup':
        if(cmd==='stock'&&tags.includes(arg)){
          lab.draft=lab.draft.includes(arg)?lab.draft.filter(k=>k!==arg):[...lab.draft,arg];
          return true;
        }
        if(cmd==='presetStock'){lab.draft=tags.slice(0,arg==='all'?8:4);return true;}
        if(cmd==='apply'){
          if(!CM.act(s,'stock',lab.draft))return false;
          lab.bet=null;lab.usable=false;lab.hint=false;lab.details=false;lab.game=game();return true;
        }
        return false;
      case 'report':
        if(cmd==='condition'&&CM.act(s,'condition',arg)){lab.bet=null;lab.usable=false;return true;}
        if(cmd==='subset'&&lab.bet&&CM.model[s.condition].rejected){lab.usable=!lab.usable;return true;}
        if(cmd==='bet'&&['yes','no','skip','reset'].includes(arg)){lab.usable=false;lab.bet=arg==='reset'?null:arg;return true;}
        return false;
      case 'mirror':return ['next','vote','guess'].includes(cmd)&&CM.act(s,cmd,arg);
    }
    return false;
  }
  function shortcut(lab,key){
    if(key==='Escape')return 'reset';
    const s=lab.s;
    if(s.tab==='report'&&!lab.bet) return {'1':'bet/yes','2':'bet/no'}[key];
    if(s.tab!=='mirror')return;
    if(s.phase==='vote1'||s.phase==='vote2'){
      const v=[...s.pair,'tie','skip'][Number(key)-1];
      if(v)return 'vote/'+v;
    }else if(s.phase==='predict'){
      const v=['up','down','same','skip'][Number(key)-1];
      if(v)return 'guess/'+v;
    }else if((s.phase==='first'||s.phase==='second')&&['Enter',' '].includes(key))return 'next';
  }
  return Object.freeze({create,activate,shortcut,tags});
})();
