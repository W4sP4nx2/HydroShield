(function () {
  "use strict";

  const DEG = Math.PI / 180;
  const SITES = {
    itajai: { name: "Itajaí", lat: -26.9101, lon: -48.6705, side: 1 },
    blumenau: { name: "Blumenau", lat: -26.925, lon: -49.065, side: -1 },
  };
  const HOME = { latitude: -9, longitude: -35, zoom: 1 };
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

  function cameraAt(latitude, longitude) {
    const latitudeRadians = latitude * DEG;
    const longitudeRadians = longitude * DEG;
    const sinLatitude = Math.sin(latitudeRadians);
    const cosLatitude = Math.cos(latitudeRadians);
    const sinLongitude = Math.sin(longitudeRadians);
    const cosLongitude = Math.cos(longitudeRadians);
    return {
      east: [-sinLongitude, cosLongitude, 0],
      north: [-sinLatitude * cosLongitude, -sinLatitude * sinLongitude, cosLatitude],
      view: [cosLatitude * cosLongitude, cosLatitude * sinLongitude, sinLatitude],
    };
  }

  function project(camera, latitude, longitude) {
    const lat = latitude * DEG;
    const lon = longitude * DEG;
    const vx = Math.cos(lat) * Math.cos(lon);
    const vy = Math.cos(lat) * Math.sin(lon);
    const vz = Math.sin(lat);
    const dot = (basis) => vx * basis[0] + vy * basis[1] + vz * basis[2];
    return { x: dot(camera.east), y: dot(camera.north), depth: dot(camera.view) };
  }

  function renderSphere(surface, camera, resolution, texture) {
    const context = surface.getContext("2d");
    if (surface.width !== resolution) {
      surface.width = resolution;
      surface.height = resolution;
    }
    const imageData = context.createImageData(resolution, resolution);
    const data = imageData.data;
    const halfSize = resolution / 2;
    const { east, north, view } = camera;
    const width = texture?.width || 0;
    const height = texture?.height || 0;
    const source = texture?.data;
    const textureScaleX = width / (2 * Math.PI);
    const textureScaleY = height / Math.PI;
    for (let row = 0; row < resolution; row += 1) {
      const y = 1 - (row + 0.5) / halfSize;
      const yy = y * y;
      for (let column = 0; column < resolution; column += 1) {
        const x = (column + 0.5) / halfSize - 1;
        const lengthSquared = x * x + yy;
        if (lengthSquared >= 1) continue;

        const z = Math.sqrt(1 - lengthSquared);
        const index = 4 * (row * resolution + column);
        const light = 0.53 + 0.52 * Math.max(0, -0.32 * x + 0.46 * y + 0.81 * z);
        const limb = (1 - z) ** 2.6;
        let r = 9, g = 39, b = 59;

        if (source) {
          const wx = x * east[0] + y * north[0] + z * view[0];
          const wy = x * east[1] + y * north[1] + z * view[1];
          const wz = y * north[2] + z * view[2];
          const u = Math.floor((Math.atan2(wy, wx) + Math.PI) * textureScaleX) % width;
          const v = clamp(Math.floor((Math.PI / 2 - Math.asin(clamp(wz, -1, 1))) * textureScaleY), 0, height - 1);
          const sourceIndex = (u + v * width) * 4;
          const red = source[sourceIndex];
          const green = source[sourceIndex + 1];
          const blue = source[sourceIndex + 2];
          r = 9 + 0.78 * red + 0.08 * green;
          g = 32 + 0.85 * green + 0.06 * red;
          b = 57 + 0.66 * blue + 0.12 * red;
        }

        data[index] = r * light + 4 * limb;
        data[index + 1] = g * light + 32 * limb;
        data[index + 2] = b * light + 52 * limb;
        data[index + 3] = Math.min(255, (1 - Math.sqrt(lengthSquared)) * halfSize * 255);
      }
    }
    context.putImageData(imageData, 0, 0);
  }

  function traceGrid(context, camera, centerX, centerY, radius) {
    function trace(latitude, longitude) {
      const count = latitude === null ? 72 : 144;
      let connected = false;
      context.beginPath();
      for (let i = 0; i <= count; i += 1) {
        const lat = latitude ?? i * 2.5 - 90;
        const lon = longitude ?? i * 2.5 - 180;
        const point = project(camera, lat, lon);
        if (point.depth <= 0.015) {
          connected = false;
          continue;
        }
        const x = centerX + radius * point.x;
        const y = centerY - radius * point.y;
        if (connected) context.lineTo(x, y);
        else context.moveTo(x, y);
        connected = true;
      }
      context.stroke();
    }
    context.save();
    context.lineWidth = 0.65;
    context.strokeStyle = "rgba(130,195,214,.23)";
    for (let longitude = -180; longitude < 180; longitude += 30) trace(null, longitude);
    for (let latitude = -60; latitude <= 60; latitude += 30) trace(latitude, null);
    context.restore();
  }

  function drawSite(context, key, site, centerX, centerY, radius, camera, width, selected) {
    const point = project(camera, site.lat, site.lon);
    if (point.depth < 0.25) return null;
    const x = centerX + radius * point.x;
    const y = centerY - radius * point.y;
    const active = key === selected;
    const lineOffset = site.side * (active ? 48 : 33);
    const labelHeight = 26;
    context.save();
    context.font = "600 12px system-ui, -apple-system, sans-serif";
    const labelWidth = Math.ceil(context.measureText(site.name).width) + 24;
    const desiredX = x + lineOffset;
    const labelX = clamp(site.side > 0 ? desiredX : desiredX - labelWidth, 7, width - labelWidth - 7);
    const labelY = y - (site.side > 0 ? 38 : 0);
    const connectionX = site.side > 0 ? labelX : labelX + labelWidth;
    const connectionY = labelY + labelHeight / 2;

    context.lineWidth = 1;
    context.strokeStyle = active ? "#80f5d8" : "rgba(161,213,225,.72)";
    context.beginPath();
    context.moveTo(x, y);
    context.lineTo(x + site.side * 14, connectionY);
    context.lineTo(connectionX, connectionY);
    context.stroke();

    if (active) {
      context.fillStyle = "rgba(104,243,208,.16)";
      context.beginPath();
      context.arc(x, y, 13, 0, 2 * Math.PI);
      context.fill();
    }
    context.fillStyle = active ? "#74f4d5" : "#c0dfe9";
    context.beginPath();
    context.arc(x, y, active ? 4.4 : 3.5, 0, 2 * Math.PI);
    context.fill();

    context.fillStyle = active ? "#113b3c" : "#0b2334";
    context.beginPath();
    if (typeof context.roundRect === "function") context.roundRect(labelX, labelY, labelWidth, labelHeight, 5);
    else context.rect(labelX, labelY, labelWidth, labelHeight);
    context.fill();
    context.strokeStyle = active ? "#57bda7" : "#4b7c91";
    context.stroke();
    context.fillStyle = active ? "#b8ffe9" : "#e2f2f8";
    context.textBaseline = "middle";
    context.fillText(site.name, labelX + 12, labelY + labelHeight / 2 + 0.5);
    context.restore();

    return { key, x, y, labelX, labelY, labelWidth, labelHeight };
  }

  function initGlobe(canvas, { onSelect = () => {}, selected = "itajai", sites = SITES, onLocked, world } = {}) {
    const context = canvas.getContext("2d");
    const surface = document.createElement("canvas");
    let texture = null;
    let textureRenderPending = false;
    let view = { ...HOME };
    let dragging = null;
    let markers = [];
    let frame = 0;
    let renderRevision = 0;
    let renderedRevision = -1;
    if (!Object.hasOwn(sites, selected)) selected = Object.keys(sites)[0];
    let countries = [];
    let overlays = {grid:true,water:true};

    function draw() {
      frame = 0;
      // Use layout pixels so an entrance transition cannot move the hit targets.
      const bounds = {width:canvas.clientWidth,height:canvas.clientHeight};
      if (bounds.width < 2 || bounds.height < 2) return;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const pixelWidth = Math.round(bounds.width * dpr);
      const pixelHeight = Math.round(bounds.height * dpr);
      if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
        canvas.width = pixelWidth;
        canvas.height = pixelHeight;
      }
      context.setTransform(dpr, 0, 0, dpr, 0, 0);
      context.clearRect(0, 0, bounds.width, bounds.height);
      const centerX = bounds.width / 2;
      const centerY = bounds.height / 2;
      const radius = Math.min(bounds.width, bounds.height) * 0.435 * view.zoom;
      const resolution = Math.round(clamp(radius * (dragging ? 1.2 : 2.45), 220, 780));
      const camera = cameraAt(view.latitude, view.longitude);
      if (renderedRevision !== renderRevision || surface.width !== resolution) {
        renderSphere(surface, camera, resolution, texture);
        renderedRevision = renderRevision;
      }

      const atmosphere = context.createRadialGradient(centerX, centerY, radius * 0.96, centerX, centerY, radius * 1.14);
      atmosphere.addColorStop(0, "rgba(83,190,240,0)");
      atmosphere.addColorStop(0.22, "rgba(75,175,226,.26)");
      atmosphere.addColorStop(0.50, "rgba(51,136,201,.09)");
      atmosphere.addColorStop(1, "rgba(33,108,165,0)");
      context.fillStyle = atmosphere;
      context.fillRect(0, 0, bounds.width, bounds.height);
      context.imageSmoothingQuality = "high";
      context.drawImage(surface, centerX - radius, centerY - radius, radius * 2, radius * 2);

      if (overlays.grid) traceGrid(context, camera, centerX, centerY, radius);
      context.beginPath();
      context.strokeStyle = "rgba(148,219,246,.45)";
      context.lineWidth = 0.8;
      context.arc(centerX, centerY, radius - 0.5, 0, 2 * Math.PI);
      context.stroke();

      // The local atlas supplies two Natural Earth polygons. Clip the far
      // hemisphere and use precisely the same paths for pointer selection.
      countries = [];
      for (const [key, site] of Object.entries(sites)) {
        if (!site.boundary) continue;
        const path = new Path2D();
        const points = site.boundary.map(([lon, lat]) => project(camera, lat, lon));
        if (points.some(p => p.depth <= 0)) continue;
        for (const p of points) path.lineTo(centerX + radius * p.x, centerY - radius * p.y);
        path.closePath();
        context.fillStyle = "rgba(19,213,115,.59)";
        context.fill(path);
        context.strokeStyle = "#74ffad";
        context.lineWidth = 1.35;
        context.stroke(path);
        countries.push({key, path});
      }
      if (world && overlays.water) {
        window.HydroShieldAtlasLayers.world(context, (lat,lon)=>{
          const p = project(camera,lat,lon);
          return p.depth > 0 ? [centerX+radius*p.x,centerY-radius*p.y] : null;
        }, world, sites);
      }
      markers = Object.entries(sites)
        .sort(([keyA], [keyB]) => Number(keyA === selected) - Number(keyB === selected))
        .map(([key, site]) => drawSite(context, key, site, centerX, centerY, radius, camera, bounds.width, selected))
        .filter(Boolean);
    }

    function invalidate(changeSurface = false) {
      if (changeSurface) renderRevision += 1;
      if (!frame) frame = requestAnimationFrame(draw);
    }

    function select(key) {
      if (Object.hasOwn(sites, key)) {
        selected = key;
        invalidate();
      }
    }

    function focus(key) {
      if (!Object.hasOwn(sites, key)) return;
      const site = sites[key];
      selected = key;
      view = site.focus ? {...site.focus} : {latitude:site.lat+6, longitude:site.lon+8, zoom:Math.max(view.zoom,1.15)};
      invalidate(true);
    }

    function changeZoom(scale) {
      view.zoom = clamp(view.zoom * scale, 0.70, world ? 8 : 1.65);
      invalidate();
    }

    function reset() {
      view = { ...HOME };
      invalidate(true);
    }

    function choose(key) {
      select(key);
      onSelect(key);
    }

    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || dragging) return;
      dragging = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: false };
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!dragging || dragging.id !== event.pointerId) return;
      const dx = event.clientX - dragging.x;
      const dy = event.clientY - dragging.y;
      if (!dragging.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
      dragging = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: true };
      view.longitude = (view.longitude - dx * 0.32 / view.zoom + 540) % 360 - 180;
      view.latitude = clamp(view.latitude + dy * 0.32 / view.zoom, -82, 82);
      invalidate(true);
    });

    function finishPointer(event) {
      if (!dragging || dragging.id !== event.pointerId) return;
      const clicked = !dragging.moved && event.type === "pointerup";
      dragging = null;
      if (clicked) {
        const bounds = canvas.getBoundingClientRect();
        const x = (event.clientX-bounds.left)*canvas.clientWidth/bounds.width;
        const y = (event.clientY-bounds.top)*canvas.clientHeight/bounds.height;
        // When two pins are closer than a touch target, choose the nearer pin.
        const distance = marker => Math.hypot(x-marker.x,y-marker.y);
        const site = markers.find((marker) => (
          x >= marker.labelX && x <= marker.labelX + marker.labelWidth
          && y >= marker.labelY && y <= marker.labelY + marker.labelHeight
        )) ?? markers.filter(marker => distance(marker)<=13).sort((a,b)=>distance(a)-distance(b))[0];
        const dpr = Math.min(2, window.devicePixelRatio || 1);
        const hit = site ?? countries.find(({path}) => context.isPointInPath(path, x * dpr, y * dpr));
        if (hit) choose(hit.key);
        else if (onLocked) onLocked();
      }
      invalidate();
    }
    canvas.addEventListener("pointerup", finishPointer);
    canvas.addEventListener("pointercancel", finishPointer);
    canvas.addEventListener("lostpointercapture", finishPointer);

    canvas.tabIndex = 0;
    canvas.addEventListener("keydown", (event) => {
      const key = event.key;
      if (key === "+" || key === "=") changeZoom(1.18);
      else if (key === "-") changeZoom(1 / 1.18);
      else if (key === "Home") reset();
      else if (key === "Enter" || key === " ") choose(selected);
      else if (key === "ArrowRight" || key === "ArrowLeft") {
        view.longitude += key === "ArrowRight" ? 8 : -8;
        invalidate(true);
      } else if (key === "ArrowUp" || key === "ArrowDown") {
        view.latitude = clamp(view.latitude + (key === "ArrowUp" ? 8 : -8), -82, 82);
        invalidate(true);
      } else {
        return;
      }
      event.preventDefault();
    });
    canvas.style.touchAction = "none";
    canvas.style.cursor = "grab";
    const resize = new ResizeObserver(() => invalidate());
    resize.observe(canvas);

    function paint() {
      if (!window.HYDROSHIELD_EARTH_TEXTURE || texture || textureRenderPending) return;
      textureRenderPending = true;
      const textureImage = new Image();
      textureImage.onload = () => {
        if (!textureRenderPending) return;
        const textureCanvas = document.createElement("canvas");
        textureCanvas.width = textureImage.width;
        textureCanvas.height = textureImage.height;
        const textureContext = textureCanvas.getContext("2d");
        textureContext.drawImage(textureImage, 0, 0);
        texture = textureContext.getImageData(0, 0, textureImage.width, textureImage.height);
        invalidate(true);
      };
      textureImage.src = window.HYDROSHIELD_EARTH_TEXTURE;
    }
    paint();
    window.addEventListener("hydroshield-part", paint);  // The hosted site loads the picture when its page opens.
    invalidate(true);
    return {
      focus,
      overlays(options) { overlays=options; invalidate(); },
      setSelected: select,
      reset,
      zoomIn: () => changeZoom(1.18),
      zoomOut: () => changeZoom(1 / 1.18),
      destroy() {
        textureRenderPending = false;
        window.removeEventListener("hydroshield-part", paint);
        resize.disconnect();
        if (frame) cancelAnimationFrame(frame);
      },
    };
  }

  window.HydroShieldGlobe = { initGlobe };
}());
