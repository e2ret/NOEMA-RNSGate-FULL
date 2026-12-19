function chatIsMobile(){ return window.innerWidth<=600; }
function chatShowContacts(){
  if(!chatIsMobile()) return;
  document.getElementById("chat-contacts-pane").style.display="flex";
  document.getElementById("chat-msgs-pane").style.display="none";
}
function chatShowMessages(){
  if(!chatIsMobile()) return;
  document.getElementById("chat-contacts-pane").style.display="none";
  document.getElementById("chat-msgs-pane").style.display="flex";
}

(function(){
  var svg=document.getElementById("screen-frame");
  var NS="http://www.w3.org/2000/svg";
  function node(name, attrs){
    var el=document.createElementNS(NS, name);
    for(var k in attrs) el.setAttribute(k, attrs[k]);
    return el;
  }
  function ticks(x0, x1, y, dir){
    var g=node("g", {"stroke":"#7f93a3", "stroke-width":"1", "opacity":".55"});
    var pitch=8, heights=[3,4,3,6,3,4,3,7];
    var i=0;
    for(var x=x0; x<=x1-1; x+=pitch){
      var len=heights[i % heights.length];
      g.appendChild(node("line", {
        x1:x, y1:y, x2:x, y2:y + dir*len
      }));
      i++;
    }
    return g;
  }
  function draw(){
    var w=window.innerWidth, h=window.innerHeight;
    if(w<80||h<80) return;
    svg.setAttribute("viewBox", "0 0 "+w+" "+h);
    svg.replaceChildren();
    var inset=8, cut=14, gap=5, drop=20;
    var y=inset;
    var x0=inset+cut+gap, x1=w-inset-cut-gap;
    var clock=document.getElementById("frame-clock");
    var narrow=w<720;
    var nW;
    if(narrow){
      nW=Math.max(180, w-(inset+cut+gap)*2-24);
      if(clock){
        var fit=nW-drop*2-12, size=13;
        clock.style.letterSpacing=".02em";
        clock.style.fontSize=size+"px";
        while(size>8 && clock.scrollWidth>fit){
          size-=0.5;
          clock.style.fontSize=size+"px";
        }
      }
    }else{
      if(clock){ clock.style.fontSize=""; clock.style.letterSpacing=""; }
      var need=clock?Math.ceil(clock.getBoundingClientRect().width)+72:360;
      nW=Math.max(220, Math.min(w-96, Math.max(Math.round(w*0.24), need)));
    }
    var n0=(w-nW)/2, n1=(w+nW)/2;
    var line=node("path", {
      d:[
        "M", x0, y, "H", n0,
        "M", n0, y, "L", n0+drop, y+drop,
        "M", n0+drop, y+drop, "H", n1-drop,
        "M", n1-drop, y+drop, "L", n1, y,
        "M", n1, y, "H", x1,
        "M", inset, inset+cut+gap, "V", h-inset-cut-gap,
        "M", w-inset, inset+cut+gap, "V", h-inset-cut-gap,
        "M", x0, h-inset, "H", x1
      ].join(" "),
      fill:"none", stroke:"#7d92a2", "stroke-width":"1", opacity:".62"
    });
    svg.appendChild(line);
    var slash=node("g", {stroke:"#9eb4c4", "stroke-width":"1.5", "stroke-linecap":"square", opacity:".9"});
    var a=inset+4, b=inset+cut-3;
    [[a,b,b,a],[w-a,b,w-b,a],[a,h-b,b,h-a],[w-a,h-b,w-b,h-a]].forEach(function(p){
      slash.appendChild(node("line", {x1:p[0], y1:p[1], x2:p[2], y2:p[3]}));
    });
    svg.appendChild(slash);
    var rulerOff=4;
    svg.appendChild(ticks(x0+8, n0-8, y+rulerOff, 1));
    svg.appendChild(ticks(n0+drop+8, n1-drop-8, y+drop+rulerOff, 1));
    svg.appendChild(ticks(n1+8, x1-8, y+rulerOff, 1));
    svg.appendChild(ticks(x0+8, x1-8, h-inset-rulerOff, -1));
  }
  draw();
  window.addEventListener("resize", draw);
  window._redrawFrame=draw;
})();
