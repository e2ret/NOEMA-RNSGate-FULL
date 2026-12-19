            document.getElementById("nn-rbrowser-link").href="http://"+window.location.hostname+":5000";
            fetch("/api/nomadnet/status").then(r=>r.json()).then(d=>{
              if(d.page_addr) document.getElementById("nn-chat-link").href="http://"+window.location.hostname+":5000/?url="+encodeURIComponent(d.page_addr+":/page/nomadnet.mu");
            }).catch(()=>{});

          fetch("/api/nomadnet/node_name").then(r=>r.json()).then(d=>{
            document.getElementById("nn-node-name").value = d.node_name || "";
          }).catch(()=>{});

        var _rbHost = "http://"+window.location.hostname+":5000";
        // the frame is loaded only while the rBrowser panel is open (see nav()): a hidden page kept running and stalled this one every 2 s
        document.getElementById("rbrowser-link").href = _rbHost;

        // Default 5001; overwritten from /etc/reticulum/wardrive_map.json via API so a
        // manual port change (e.g. 8082 when 5001 is taken) still drives the iframe.
        var _wardriveHost = "http://"+window.location.hostname+":5001";
        var _WD_BEACON_KEY = "noema-wardrive-beacon";
        var _WD_BEACONS_LIST_KEY = "noema-wardrive-beacons";
        function _normBeaconHash(h){ return String(h||"").replace(/[^0-9a-fA-F]/g,"").toLowerCase(); }
        function _shortBeaconHash(h){
          return h.length > 14 ? (h.slice(0,8) + "…" + h.slice(-6)) : h;
        }
        function _loadSavedBeacons(){
          try{
            var raw = JSON.parse(localStorage.getItem(_WD_BEACONS_LIST_KEY) || "[]");
            if(!Array.isArray(raw)) return [];
            var seen = {}, out = [];
            raw.forEach(function(item){
              var isStr = (typeof item === "string");
              var h = _normBeaconHash(isStr ? item : (item && item.hash));
              var name = isStr ? "" : String((item && (item.name || item.label)) || "").trim().slice(0, 32);
              if(h.length >= 8 && !seen[h]){ seen[h] = 1; out.push({hash: h, name: name}); }
            });
            return out;
          }catch(e){ return []; }
        }
        function _storeSavedBeacons(list){
          try{ localStorage.setItem(_WD_BEACONS_LIST_KEY, JSON.stringify(list)); }catch(e){}
        }
        function _addSavedBeacon(h){
          if(!h || h.length < 8) return;
          var list = _loadSavedBeacons();
          if(!list.some(function(x){ return x.hash === h; })){
            list.push({hash: h, name: ""});
            _storeSavedBeacons(list);
          }
        }
        function _renameSavedBeacon(h, name){
          var clean = String(name || "").trim().slice(0, 32);
          var list = _loadSavedBeacons().map(function(x){
            return x.hash === h ? {hash: x.hash, name: clean} : x;
          });
          _storeSavedBeacons(list);
          _renderSavedBeacons();
        }
        function _renderSavedBeacons(){
          var bar = document.getElementById("wardrive-saved-bar");
          if(!bar) return;
          var list = _loadSavedBeacons();
          var active = _normBeaconHash(localStorage.getItem(_WD_BEACON_KEY)||"");
          if(active && active.length >= 8 && !list.some(function(x){ return x.hash === active; })){
            list.push({hash: active, name: ""});
            _storeSavedBeacons(list);
          }
          bar.replaceChildren();
          if(!list.length){ bar.style.display = "none"; return; }
          bar.style.display = "flex";
          var lbl = document.createElement("span");
          lbl.className = "wd-saved-lbl";
          lbl.textContent = (typeof t==="function" ? t("wardrive_saved_label") : "") || "Saved";
          bar.appendChild(lbl);
          list.forEach(function(item){
            var h = item.hash;
            var chip = document.createElement("div");
            chip.className = "wd-beacon-chip" + (h === active ? " active" : "");
            chip.title = item.name ? (item.name + " · " + h) : h;
            chip.addEventListener("click", function(){ selectSavedBeacon(h); });
            var txt = document.createElement("span");
            txt.textContent = item.name || _shortBeaconHash(h);
            chip.appendChild(txt);
            var edit = document.createElement("button");
            edit.type = "button";
            edit.className = "wd-beacon-edit";
            edit.title = (typeof t==="function" ? t("wardrive_beacon_rename") : "") || "Rename";
            edit.textContent = "✎";
            edit.addEventListener("click", function(ev){
              ev.stopPropagation();
              var inp = document.createElement("input");
              inp.type = "text";
              inp.className = "wd-beacon-name-inp";
              inp.value = item.name || "";
              inp.maxLength = 32;
              inp.placeholder = (typeof t==="function" ? t("wardrive_beacon_name_ph") : "") || "Name";
              inp.addEventListener("click", function(e){ e.stopPropagation(); });
              var done = false;
              function commit(){
                if(done) return;
                done = true;
                _renameSavedBeacon(h, inp.value);
              }
              inp.addEventListener("keydown", function(e){
                if(e.key === "Enter"){
                  e.preventDefault();
                  if(e.isComposing || e.keyCode === 229) return;
                  commit();
                }
                else if(e.key === "Escape"){ e.preventDefault(); done = true; _renderSavedBeacons(); }
              });
              inp.addEventListener("blur", commit);
              chip.replaceChild(inp, txt);
              edit.style.display = "none";
              inp.focus();
              inp.select();
            });
            chip.appendChild(edit);
            var del = document.createElement("button");
            del.type = "button";
            del.className = "wd-beacon-del";
            del.title = (typeof t==="function" ? t("wardrive_beacon_del") : "") || "Remove";
            del.textContent = "×";
            del.addEventListener("click", function(ev){
              ev.stopPropagation();
              deleteSavedBeacon(h);
            });
            chip.appendChild(del);
            bar.appendChild(chip);
          });
        }
        function selectSavedBeacon(h){
          var el = document.getElementById("wardrive-beacon");
          if(el) el.value = h;
          localStorage.setItem(_WD_BEACON_KEY, h);
          _renderSavedBeacons();
          var frame = document.getElementById("wardrive-frame");
          if(frame) frame.src = wardriveMapUrl();
        }
        function deleteSavedBeacon(h){
          var list = _loadSavedBeacons().filter(function(x){ return x.hash !== h; });
          _storeSavedBeacons(list);
          var active = _normBeaconHash(localStorage.getItem(_WD_BEACON_KEY)||"");
          if(active === h){
            clearWardriveBeacon();
          }else{
            _renderSavedBeacons();
          }
        }
        function wardriveMapUrl(){
          var h = _normBeaconHash(localStorage.getItem(_WD_BEACON_KEY)||"");
          return h ? (_wardriveHost+"/?sender="+encodeURIComponent(h)) : _wardriveHost;
        }
        function _fillWardriveBeaconInput(){
          var el = document.getElementById("wardrive-beacon");
          if(el) el.value = _normBeaconHash(localStorage.getItem(_WD_BEACON_KEY)||"");
          _renderSavedBeacons();
        }
        function applyWardriveBeacon(){
          var el = document.getElementById("wardrive-beacon");
          var h = _normBeaconHash(el && el.value);
          if(h){
            localStorage.setItem(_WD_BEACON_KEY, h);
            _addSavedBeacon(h);
          }else{
            localStorage.removeItem(_WD_BEACON_KEY);
          }
          if(el) el.value = h;
          _renderSavedBeacons();
          var frame = document.getElementById("wardrive-frame");
          if(frame) frame.src = wardriveMapUrl();
        }
        function clearWardriveBeacon(){
          localStorage.removeItem(_WD_BEACON_KEY);
          var el = document.getElementById("wardrive-beacon");
          if(el) el.value = "";
          _renderSavedBeacons();
          var frame = document.getElementById("wardrive-frame");
          if(frame) frame.src = _wardriveHost;
        }
        async function clearWardriveDb(){
          var msg = (typeof t==="function" ? t("wardrive_db_clear_confirm") : "") ||
            "Delete all coverage points from the wardrive database on this gateway?";
          if(!(await uiConfirm({title: (typeof t==="function"?t("txt_confirm_title"):"Confirm"), body: msg, danger: true, okLabel: (typeof t==="function"?t("wardrive_db_clear"):"Clear DB")}))) return;
          try{
            var r = await fetch((typeof API!=="undefined"?API:"")+"/api/wardrive/clear", {method:"POST"});
            var d = await r.json();
            if(!d.ok){ alert(d.error || "clear failed"); return; }
            var done = ((typeof t==="function" ? t("wardrive_db_clear_done") : "") || "Deleted {n} points")
              .replace("{n}", String(d.deleted||0));
            if(typeof toast==="function") toast(done); else alert(done);
            var frame = document.getElementById("wardrive-frame");
            if(frame){
              var u = wardriveMapUrl();
              frame.src = u + (u.indexOf("?") >= 0 ? "&" : "?") + "_=" + Date.now();
            }
          }catch(e){ alert(String(e)); }
        }
        function _refreshWardriveHost(){
          return fetch((typeof API!=="undefined"?API:"")+"/api/wardrive/map").then(function(r){ return r.json(); }).then(function(d){
            var p = parseInt(d && d.port, 10);
            if(p > 0 && p < 65536) _wardriveHost = "http://"+window.location.hostname+":"+p;
          }).catch(function(){});
        }
        _fillWardriveBeaconInput();
        _refreshWardriveHost();
