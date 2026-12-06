
(function(){
  var q=document.getElementById('q');
  var chips=Array.prototype.slice.call(document.querySelectorAll('[data-filter]'));
  var state={kind:'all',kw:''};
  function visible(el){
    var k=el.getAttribute('data-kind');
    var kindOk=(state.kind==='all'||k===null||k===state.kind);
    var text=(el.getAttribute('data-search')||'').toLowerCase();
    return kindOk&&(!state.kw||text.indexOf(state.kw)>=0);
  }
  function apply(){
    Array.prototype.slice.call(document.querySelectorAll('[data-search]')).forEach(function(el){
      el.style.display=visible(el)?'':'none';
    });
    Array.prototype.slice.call(document.querySelectorAll('[data-group]')).forEach(function(g){
      var rows=Array.prototype.slice.call(g.querySelectorAll('[data-search]'));
      g.style.display=rows.some(function(r){return r.style.display!=='none'})?'':'none';
    });
    Array.prototype.slice.call(document.querySelectorAll('[data-empty]')).forEach(function(el){
      var box=document.getElementById(el.getAttribute('data-empty'));
      if(!box)return;
      var rows=Array.prototype.slice.call(box.querySelectorAll('[data-search]'));
      el.style.display=rows.some(function(r){return r.style.display!=='none'})?'none':'block';
    });
  }
  chips.forEach(function(c){c.addEventListener('click',function(){
    chips.forEach(function(x){x.classList.remove('on')});
    c.classList.add('on'); state.kind=c.getAttribute('data-filter'); apply();
  });});
  if(q){q.addEventListener('input',function(){state.kw=q.value.trim().toLowerCase();apply();});}
  Array.prototype.slice.call(document.querySelectorAll('.row.click')).forEach(function(r){
    r.addEventListener('click',function(){r.classList.toggle('open');});
  });
  apply();
})();
