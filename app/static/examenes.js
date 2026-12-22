/* Generador y corrector de exámenes — réplica funcional del original */
(function(){
  var $ = function(id){return document.getElementById(id);};
  var BASE = window.toolBase || "/demo/examenes";
  var TOKEN = window.sessionToken || "demo";
  function api(path) {
    if (!TOKEN || TOKEN === "demo") return BASE + path;
    return BASE + path + (path.indexOf("?") === -1 ? "?" : "&") + "session=" + encodeURIComponent(TOKEN);
  }
  var EXAM = null, ANSWERS = {mc:{},open:{},short:{},long:{}}, IMAGES = [];
  var KEY = "genex_";

  function esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");}
  function cambiarTema(){
    var light=document.body.classList.toggle("light");
    localStorage.setItem("ui_theme",light?"light":"dark");
    $("btn-theme").textContent=light?"Modo oscuro":"Modo claro";
  }

  // init
  if(localStorage.getItem("ui_theme")==="light"){document.body.classList.add("light");$("btn-theme").textContent="Modo oscuro";}

  function post(path,body,isForm){
    var opts=isForm?{method:"POST",body:body}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})};
    return fetch(api(path),opts).then(function(r){return r.json().then(function(d){if(!r.ok)throw new Error(d.error||("HTTP "+r.status));return d;});});
  }
  function showView(v){["view-setup","view-exam","view-results"].forEach(function(x){$(x).classList.toggle("hidden",x!==v);});}

  // ---- Extracción de ficheros ----
  $("f-files").addEventListener("change",function(){
    var files=Array.from(this.files||[]); if(!files.length)return;
    $("extract-status").textContent="Extrayendo...";
    var fd=new FormData(); files.forEach(function(f){fd.append("files",f);});
    post("/materiales",fd,true).then(function(d){
      $("notes").value=d.text;
      IMAGES=d.images||[];
      $("extract-status").textContent="Extraídos "+d.count+" fichero(s) ("+d.text.length+" chars).";
    }).catch(function(e){$("extract-status").textContent="Error: "+e.message;});
  });

  // ---- Generación ----
  function cargarDemo(){
    post("/demoexam",{}).then(function(d){
      EXAM=d.exam; ANSWERS={mc:{},open:{},short:{},long:{}};
      renderExam(); showView("view-exam");
    });
  }
  function generar(){
    var notes=$("notes").value.trim();
    if(!notes){$("gen-status").textContent="Pega o sube apuntes primero.";return;}
    var sel=[];
    if($("t-test").checked)sel.push("Tipo Test (opción múltiple)");
    if($("t-tf").checked)sel.push("Verdadero o Falso");
    if($("t-def").checked)sel.push("Definiciones");
    if($("t-short").checked)sel.push("Problemas cortos");
    if($("t-long").checked)sel.push("Problemas largos");
    var instr=[sel.length?"Incluye únicamente estos tipos de ejercicio: "+sel.join(", ")+".":"",$("instr").value.trim()].filter(Boolean).join("\n");
    $("gen-status").textContent="Generando examen...";
    post("/generar",{instrucciones:instr,material:notes})
      .then(function(d){
        EXAM=d.exam; ANSWERS={mc:{},open:{},short:{},long:{}};
        $("gen-status").textContent="Examen generado.";
        renderExam(); showView("view-exam");
      }).catch(function(e){$("gen-status").textContent="Error: "+e.message;});
  }

  // ---- Render examen ----
  function sectionTitle(t){return {multiple_choice:"Test",open_reasoning:"Redacción",short_problem:"Problemas cortos",long_problem:"Problemas largos"}[t]||t;}
  function appendMedia(parent,obj){
    if(!obj)return;
    if(typeof obj.svg==="string"&&obj.svg){
      var wrap=document.createElement("div");
      wrap.innerHTML=obj.svg.replace(/<script[\s\S]*?<\/script>/gi,"").replace(/\son\w+\s*=\s*"[^"]*"/gi,"");
      parent.appendChild(wrap);
    }
    if(typeof obj.imageIndex==="number"&&IMAGES[obj.imageIndex]){
      var img=document.createElement("img");img.src=IMAGES[obj.imageIndex];img.style.maxWidth="100%";parent.appendChild(img);
    }
  }
  function createAnswerInput(answer,value,onChange){
    var wrap=document.createElement("div");
    if(answer.kind==="numeric"){
      var i=document.createElement("input");i.type="text";i.placeholder="Número"+(answer.units?" ("+answer.units+")":"");i.value=value||"";
      i.oninput=function(){onChange(i.value);};wrap.appendChild(i);
    } else if(answer.kind==="vector"){
      var n=answer.value.length,existing=[];try{existing=JSON.parse(value);}catch(e){existing=(value||"").split(/[,;]+/).map(function(s){return s.trim();});}
      var inputs=[];
      for(var k=0;k<n;k++){(function(k){var inp=document.createElement("input");inp.type="text";inp.style.width="75px";inp.value=existing[k]||"";inp.oninput=function(){onChange(JSON.stringify(inputs.map(function(x){return x.value.trim();})));};inputs.push(inp);wrap.appendChild(inp);})(k);}
    } else if(answer.kind==="matrix"){
      var rows=answer.value.length,cols=answer.value[0].length,ex=null;try{ex=JSON.parse(value);}catch(e){}
      var grid=document.createElement("div"),inputs=[];
      for(var i=0;i<rows;i++){(function(i){var row=document.createElement("div");var ri=[];
        for(var j=0;j<cols;j++){(function(j){var inp=document.createElement("input");inp.type="text";inp.style.width="65px";var ev=ex&&ex[i]?ex[i][j]:undefined;inp.value=ev!==undefined?String(ev):"";inp.oninput=function(){onChange(JSON.stringify(inputs.map(function(rr){return rr.map(function(x){return x.value.trim();});})));};ri.push(inp);row.appendChild(inp);})(j);}
        inputs.push(ri);grid.appendChild(row);})(i);}
      wrap.appendChild(grid);
    } else if(answer.kind==="symbolic"){
      var s=document.createElement("input");s.type="text";s.placeholder="Expresión en "+(answer.variables||[]).join(", ");s.value=value||"";s.oninput=function(){onChange(s.value);};wrap.appendChild(s);
    } else if(answer.kind==="text"){
      var t=document.createElement("input");t.type="text";t.value=value||"";t.oninput=function(){onChange(t.value);};wrap.appendChild(t);
    }
    return wrap;
  }
  function renderExam(){
    if(!EXAM)return;
    $("exam-title").textContent=EXAM.title+" — "+EXAM.subject;
    var body=$("exam-body");body.innerHTML="";
    (EXAM.sections||[]).forEach(function(sec){
      var h=document.createElement("h3");h.textContent=sectionTitle(sec.type);body.appendChild(h);
      function addQ(obj,isLong){
        var d=document.createElement("div");d.className="card";d.style.padding="10px";d.style.margin="6px 0";
        d.innerHTML='<p><strong>'+esc(obj.id)+'.</strong> '+esc(obj.statement)+' <span class="small">('+(obj.points||0)+' pts)</span></p>';
        appendMedia(d,obj);
        if(sec.type==="multiple_choice"){
          obj.options.forEach(function(o){
            var lab=document.createElement("label");lab.style.display="block";lab.style.fontWeight="400";
            var r=document.createElement("input");r.type="radio";r.name=obj.id;r.value=o.id;r.style.width="auto";r.checked=ANSWERS.mc[obj.id]===o.id;
            r.onchange=function(){ANSWERS.mc[obj.id]=o.id;};lab.appendChild(r);
            lab.appendChild(document.createTextNode(" "+o.id+") "+o.text));d.appendChild(lab);
          });
        } else if(sec.type==="open_reasoning"){
          var ta=document.createElement("textarea");ta.rows=4;ta.value=ANSWERS.open[obj.id]||"";ta.oninput=function(){ANSWERS.open[obj.id]=ta.value;};d.appendChild(ta);
        } else if(sec.type==="short_problem"){
          d.appendChild(createAnswerInput(obj.answer,ANSWERS.short[obj.id]||"",function(v){ANSWERS.short[obj.id]=v;}));
        } else if(isLong){
          (obj.subparts||[]).forEach(function(sp){
            var sub=document.createElement("div");sub.style.marginLeft="12px";
            sub.innerHTML='<p><em>'+sp.id+')</em> '+esc(sp.statement)+' <span class="small">('+(sp.points||0)+' pts)</span></p>';
            appendMedia(sub,sp);
            if(!ANSWERS.long[obj.id])ANSWERS.long[obj.id]={};
            sub.appendChild(createAnswerInput(sp.answer,ANSWERS.long[obj.id][sp.id]||"",function(v){ANSWERS.long[obj.id][sp.id]=v;}));
            var proc=document.createElement("textarea");proc.rows=2;proc.placeholder="Desarrollo/procedimiento (opcional, para analizar después)";proc.dataset.procFor=obj.id+"-"+sp.id;sub.appendChild(proc);
            d.appendChild(sub);
          });
        }
        body.appendChild(d);
      }
      if(sec.type==="multiple_choice"||sec.type==="open_reasoning") (sec.questions||[]).forEach(function(q){addQ(q,false);});
      else (sec.problems||[]).forEach(function(p){addQ(p,sec.type==="long_problem");});
    });
  }

  // ---- Corrección ----
  function corregir(){
    $("submit-status").textContent="Corrigiendo...";
    post("/corregir",{exam:EXAM,answers:ANSWERS})
      .then(function(d){
        $("submit-status").textContent="Corregido.";
        $("score").textContent=d.grade.totalScore+" / "+d.grade.totalPoints;
        var body=$("results-body");body.innerHTML="";
        (d.grade.items||[]).forEach(function(it){
          var div=document.createElement("div");div.className="card";div.style.padding="10px";div.style.margin="6px 0";
          div.innerHTML='<p><strong>'+esc(it.id)+'</strong> — <span style="color:'+(it.isCorrect?"#166534":"#991b1b")+'">'+it.score+'/'+it.points+'</span></p>'+
            '<p class="small">'+esc(it.feedback)+'</p>'+
            '<details class="ayuda"><summary>Resolución correcta</summary><div class="result-note">'+esc(it.correctSolution)+'</div></details>'+
            '<div class="analyze-block" data-id="'+esc(it.id)+'"><textarea rows="2" placeholder="Pega tu desarrollo/procedimiento (opcional)"></textarea>'+
            '<button class="btn btn-sm secondary btn-analyze" type="button">Analizar mi desarrollo</button><div class="small analyze-out"></div></div>';
          body.appendChild(div);
        });
        body.querySelectorAll(".btn-analyze").forEach(function(btn){
          btn.onclick=function(){
            var block=btn.closest(".analyze-block"),id=block.dataset.id;
            var proc=block.querySelector("textarea").value.trim();
            if(!proc){block.querySelector(".analyze-out").textContent="Escribe tu desarrollo.";return;}
            block.querySelector(".analyze-out").textContent="Analizando...";
            post("/analizar",{problema:id,solucion:"",desarrollo:proc})
              .then(function(r){block.querySelector(".analyze-out").textContent=r.diagnosis+(r.suggestions&&r.suggestions.length?"\nSugerencias: "+r.suggestions.join("; "):"");})
              .catch(function(e){block.querySelector(".analyze-out").textContent="Error: "+e.message;});
          };
        });
        showView("view-results");
      }).catch(function(e){$("submit-status").textContent="Error: "+e.message;});
  }
  function nuevoExamen(){EXAM=null;ANSWERS={mc:{},open:{},short:{},long:{}};showView("view-setup");}

  // Exponer
  window.generar=generar; window.cargarDemo=cargarDemo; window.corregir=corregir;
  window.nuevoExamen=nuevoExamen; window.showView=showView; window.cambiarTema=cambiarTema;
})();
