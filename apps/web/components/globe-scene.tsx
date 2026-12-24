"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import type { ConjunctionDetail, EvaluationOverlay, ObjectKind, SpaceObject, TrackSummary } from "@/lib/scenario";

const EARTH_RADIUS_KM = 6371;
const GLOBE_RADIUS = 2.35;
const MARKER_STYLE: Record<ObjectKind, { color: number; glow: string; radius: number; halo: number }> = {
  protected: { color: 0x8dffff, glow: "49, 239, 255", radius: 0.065, halo: 0.55 },
  debris: { color: 0x9fb6c9, glow: "139, 187, 211", radius: 0.035, halo: 0.24 },
  hazardous: { color: 0xff3f72, glow: "255, 63, 114", radius: 0.07, halo: 0.62 },
};

type GlobeSceneProps = {
  objects: SpaceObject[];
  tracks: TrackSummary[];
  selectedId: string;
  evaluationOverlay?: EvaluationOverlay;
  focusEvent?: ConjunctionDetail;
};

type Marker = {
  group: THREE.Group;
  halo: THREE.Sprite;
  ring: THREE.Mesh;
  uncertainty: THREE.Mesh;
  baseHalo: number;
};

function makeHaloTexture(rgb: string): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const context = canvas.getContext("2d");
  if (context) {
    const gradient = context.createRadialGradient(64, 64, 4, 64, 64, 64);
    gradient.addColorStop(0, `rgba(${rgb}, 0.95)`);
    gradient.addColorStop(0.22, `rgba(${rgb}, 0.48)`);
    gradient.addColorStop(1, `rgba(${rgb}, 0)`);
    context.fillStyle = gradient;
    context.fillRect(0, 0, 128, 128);
  }
  return new THREE.CanvasTexture(canvas);
}

function makeMarker(object: SpaceObject, haloTexture: THREE.Texture): Marker {
  const style = MARKER_STYLE[object.kind];
  const group = new THREE.Group();
  group.visible = false;
  const dot = new THREE.Mesh(
    new THREE.SphereGeometry(style.radius, 16, 16),
    new THREE.MeshBasicMaterial({ color: style.color, depthTest: false, depthWrite: false }),
  );
  dot.renderOrder = 20;
  group.add(dot);

  const halo = new THREE.Sprite(new THREE.SpriteMaterial({
    map: haloTexture,
    transparent: true,
    opacity: object.kind === "debris" ? 0.62 : 1,
    depthTest: false,
    depthWrite: false,
  }));
  halo.renderOrder = 18;
  halo.scale.set(style.halo, style.halo, 1);
  group.add(halo);

  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(style.radius + 0.095, 0.008, 6, 32),
    new THREE.MeshBasicMaterial({ color: style.color, depthTest: false, depthWrite: false }),
  );
  ring.renderOrder = 21;
  ring.visible = false;
  group.add(ring);
  const uncertainty = new THREE.Mesh(
    new THREE.SphereGeometry(1, 24, 12),
    new THREE.MeshBasicMaterial({
      color: 0x36dce8, wireframe: true, transparent: true, opacity: 0.25,
      depthTest: false, depthWrite: false,
    }),
  );
  uncertainty.renderOrder = 17;
  uncertainty.visible = false;
  group.add(uncertainty);
  return { group, halo, ring, uncertainty, baseHalo: style.halo };
}

export function GlobeScene({ objects, tracks, selectedId, evaluationOverlay, focusEvent }: GlobeSceneProps) {
  const mountRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const markersRef = useRef<Map<string, Marker>>(new Map());
  const trajectoriesRef = useRef<Map<string, THREE.Line>>(new Map());
  const haloTexturesRef = useRef<Map<ObjectKind, THREE.Texture>>(new Map());
  const overlaysRef = useRef<{ measurement: THREE.Mesh; truth: THREE.Mesh } | null>(null);
  const cameraTargetRef = useRef(new THREE.Vector3());
  const currentLookRef = useRef(new THREE.Vector3());
  const minDistanceRef = useRef(8.3);
  const focusRef = useRef<{
    group: THREE.Group;
    protectedLine: THREE.Line;
    debrisLine: THREE.Line;
    missLine: THREE.Line;
    tcaMarker: THREE.Mesh;
  } | null>(null);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    const scene = new THREE.Scene();
    sceneRef.current = scene;
    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
    camera.position.set(0, 0.2, 7.4);
    camera.lookAt(0, 0, 0);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    mount.appendChild(renderer.domElement);

    scene.add(new THREE.AmbientLight(0x6790b5, 0.28));
    const sunlight = new THREE.DirectionalLight(0xa9d8ff, 0.75);
    sunlight.position.set(4, 2.5, 5);
    scene.add(sunlight);

    const earthTexture = new THREE.TextureLoader().load("/textures/earth_atmos_2048.jpg");
    earthTexture.colorSpace = THREE.SRGBColorSpace;
    const lightsTexture = new THREE.TextureLoader().load("/textures/earth_lights_2048.png");
    lightsTexture.colorSpace = THREE.SRGBColorSpace;
    const globe = new THREE.Mesh(
      new THREE.SphereGeometry(GLOBE_RADIUS, 64, 48),
      new THREE.MeshPhongMaterial({
        map: earthTexture,
        color: 0x7292a8,
        emissiveMap: lightsTexture,
        emissive: 0xffd9a1,
        emissiveIntensity: 1.8,
        shininess: 7,
      }),
    );
    globe.rotation.y = -0.15;
    scene.add(globe);

    const gridMaterial = new THREE.LineBasicMaterial({
      color: 0x4c9cc5, transparent: true, opacity: 0.12, depthWrite: false,
    });
    const gridRadius = GLOBE_RADIUS * 1.002;
    for (const latitude of [-60, -30, 0, 30, 60]) {
      const lat = latitude * Math.PI / 180;
      const points: THREE.Vector3[] = [];
      for (let step = 0; step <= 128; step += 1) {
        const lon = step / 128 * Math.PI * 2;
        points.push(new THREE.Vector3(
          gridRadius * Math.cos(lat) * Math.cos(lon),
          gridRadius * Math.sin(lat),
          gridRadius * Math.cos(lat) * Math.sin(lon),
        ));
      }
      globe.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), gridMaterial));
    }
    for (let longitude = 0; longitude < 360; longitude += 30) {
      const lon = longitude * Math.PI / 180;
      const points: THREE.Vector3[] = [];
      for (let step = 0; step <= 64; step += 1) {
        const lat = -Math.PI / 2 + step / 64 * Math.PI;
        points.push(new THREE.Vector3(
          gridRadius * Math.cos(lat) * Math.cos(lon),
          gridRadius * Math.sin(lat),
          gridRadius * Math.cos(lat) * Math.sin(lon),
        ));
      }
      globe.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), gridMaterial));
    }

    const glow = new THREE.Mesh(
      new THREE.SphereGeometry(GLOBE_RADIUS * 1.015, 48, 32),
      new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        side: THREE.BackSide,
        uniforms: { glowColor: { value: new THREE.Color(0x168fff) } },
        vertexShader: `varying vec3 vNormal; varying vec3 vView; void main() { vec4 mv = modelViewMatrix * vec4(position, 1.0); vNormal = normalize(normalMatrix * normal); vView = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }`,
        fragmentShader: `uniform vec3 glowColor; varying vec3 vNormal; varying vec3 vView; void main() { float rim = pow(1.0 - abs(dot(vNormal, vView)), 3.0); gl_FragColor = vec4(glowColor, rim * 0.34); }`,
      }),
    );
    scene.add(glow);

    const starPositions = new Float32Array(600 * 3);
    let seed = 127;
    const random = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    for (let index = 0; index < 600; index += 1) {
      starPositions[index * 3] = (random() - 0.5) * 25;
      starPositions[index * 3 + 1] = (random() - 0.5) * 18;
      starPositions[index * 3 + 2] = -4 - random() * 14;
    }
    const starGeometry = new THREE.BufferGeometry();
    starGeometry.setAttribute("position", new THREE.BufferAttribute(starPositions, 3));
    scene.add(new THREE.Points(starGeometry, new THREE.PointsMaterial({
      color: 0x8bbde4, size: 0.025, transparent: true, opacity: 0.75,
    })));

    const measurement = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.095),
      new THREE.MeshBasicMaterial({ color: 0xffffff, depthTest: false, depthWrite: false }),
    );
    const truth = new THREE.Mesh(
      new THREE.TorusGeometry(0.23, 0.018, 6, 32),
      new THREE.MeshBasicMaterial({ color: 0xff67c8, depthTest: false, depthWrite: false }),
    );
    measurement.visible = false;
    truth.visible = false;
    measurement.renderOrder = truth.renderOrder = 25;
    scene.add(measurement, truth);
    overlaysRef.current = { measurement, truth };

    const focusGroup = new THREE.Group();
    focusGroup.visible = false;
    const protectedLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineBasicMaterial({ color: 0x27e8ef, transparent: true, opacity: 0.85, depthTest: false }),
    );
    const debrisLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineBasicMaterial({ color: 0xff3f72, transparent: true, opacity: 0.9, depthTest: false }),
    );
    const missLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineDashedMaterial({ color: 0xfff0ae, dashSize: 0.04, gapSize: 0.025, depthTest: false }),
    );
    const tcaMarker = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.08),
      new THREE.MeshBasicMaterial({ color: 0xffe38a, depthTest: false, depthWrite: false }),
    );
    protectedLine.renderOrder = debrisLine.renderOrder = missLine.renderOrder = 22;
    tcaMarker.renderOrder = 24;
    focusGroup.add(protectedLine, debrisLine, missLine, tcaMarker);
    scene.add(focusGroup);
    focusRef.current = { group: focusGroup, protectedLine, debrisLine, missLine, tcaMarker };

    for (const kind of ["protected", "debris", "hazardous"] as ObjectKind[]) {
      haloTexturesRef.current.set(kind, makeHaloTexture(MARKER_STYLE[kind].glow));
    }

    const resize = () => {
      const { width, height } = mount.getBoundingClientRect();
      if (!width || !height) return;
      camera.aspect = width / height;
      const minDistance = 5.9 / (2 * Math.tan(42 * Math.PI / 360) * camera.aspect);
      minDistanceRef.current = minDistance;
      camera.position.z = Math.max(7.4, minDistance);
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(mount);
    resize();

    let frame = 0;
    let sampledFrames = 0;
    let sampleStartedAt = 0;
    const animate = (timestamp: number) => {
      frame = window.requestAnimationFrame(animate);
      if (!sampleStartedAt) sampleStartedAt = timestamp;
      sampledFrames += 1;
      const sampleDuration = timestamp - sampleStartedAt;
      if (sampleDuration >= 1000) {
        mount.dataset.fps = (sampledFrames * 1000 / sampleDuration).toFixed(1);
        sampledFrames = 0;
        sampleStartedAt = timestamp;
      }
      currentLookRef.current.lerp(cameraTargetRef.current, 0.06);
      camera.lookAt(currentLookRef.current);
      const desiredDistance = Math.max(focusRef.current?.group.visible ? 7.25 : 7.4, minDistanceRef.current);
      camera.position.z += (desiredDistance - camera.position.z) * 0.06;
      renderer.render(scene, camera);
    };
    frame = window.requestAnimationFrame(animate);

    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      sceneRef.current = null;
      overlaysRef.current = null;
      focusRef.current = null;
      markersRef.current.clear();
      trajectoriesRef.current.clear();
      scene.traverse((object) => {
        if (object instanceof THREE.Mesh || object instanceof THREE.Line || object instanceof THREE.Points || object instanceof THREE.Sprite) {
          object.geometry?.dispose();
          const materials = Array.isArray(object.material) ? object.material : [object.material];
          materials.forEach((material) => material.dispose());
        }
      });
      earthTexture.dispose();
      lightsTexture.dispose();
      haloTexturesRef.current.forEach((texture) => texture.dispose());
      haloTexturesRef.current.clear();
      renderer.dispose();
      delete mount.dataset.fps;
      mount.removeChild(renderer.domElement);
    };
  }, []);

  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    const tracksById = new Map(tracks.map((track) => [track.object_id, track]));
    const scale = GLOBE_RADIUS / EARTH_RADIUS_KM;
    for (const object of objects) {
      let marker = markersRef.current.get(object.object_id);
      if (!marker) {
        const texture = haloTexturesRef.current.get(object.kind);
        if (!texture) continue;
        marker = makeMarker(object, texture);
        markersRef.current.set(object.object_id, marker);
        scene.add(marker.group);
      }
      const track = tracksById.get(object.object_id);
      if (!track) {
        marker.group.visible = false;
        continue;
      }
      const [x, y, z] = track.estimated_state.position_km;
      marker.group.position.set(x * scale, y * scale, z * scale);
      marker.group.visible = true;
      let trajectory = trajectoriesRef.current.get(object.object_id);
      if (!trajectory) {
        const color = object.kind === "hazardous" ? 0xff3f72 : object.kind === "protected" ? 0x38e8ff : 0x2495b7;
        trajectory = new THREE.Line(
          new THREE.BufferGeometry(),
          new THREE.LineBasicMaterial({
            color,
            transparent: true,
            opacity: object.kind === "debris" ? 0.14 : 0.48,
            depthWrite: false,
          }),
        );
        trajectory.renderOrder = 5;
        trajectoriesRef.current.set(object.object_id, trajectory);
        scene.add(trajectory);
      }
      const position = marker.group.position.clone();
      const velocity = new THREE.Vector3(...track.estimated_state.velocity_km_s);
      const trajectoryPoints: THREE.Vector3[] = [];
      if (object.kind === "hazardous") {
        const start = position.clone().addScaledVector(velocity, -420 * scale);
        const end = position.clone().addScaledVector(velocity, 420 * scale);
        for (let point = 0; point <= 40; point += 1) trajectoryPoints.push(start.clone().lerp(end, point / 40));
      } else {
        const radius = Math.max(GLOBE_RADIUS * 1.05, position.length());
        const radial = position.clone().normalize();
        const normal = position.clone().cross(velocity).normalize();
        const tangent = normal.lengthSq() > 0.1 ? normal.clone().cross(radial).normalize() : new THREE.Vector3(0, 1, 0);
        for (let point = 0; point <= 96; point += 1) {
          const angle = point / 96 * Math.PI * 2;
          trajectoryPoints.push(radial.clone().multiplyScalar(Math.cos(angle) * radius).addScaledVector(tangent, Math.sin(angle) * radius));
        }
      }
      trajectory.geometry.dispose();
      trajectory.geometry = new THREE.BufferGeometry().setFromPoints(trajectoryPoints);
      const selected = object.object_id === selectedId;
      marker.ring.visible = selected;
      marker.uncertainty.visible = selected;
      if (selected) {
        marker.uncertainty.scale.setScalar(
          Math.max(0.15, Math.min(1.5, 2 * track.position_sigma_km * scale * 8)),
        );
      }
      const haloSize = marker.baseHalo * (selected ? 1.18 : 1);
      marker.halo.scale.set(haloSize, haloSize, 1);
    }
    const visibleObjectIds = new Set(objects.map((object) => object.object_id));
    for (const [objectId, trajectory] of trajectoriesRef.current) trajectory.visible = visibleObjectIds.has(objectId);
    const overlays = overlaysRef.current;
    if (overlays) {
      overlays.measurement.visible = Boolean(evaluationOverlay);
      overlays.truth.visible = Boolean(evaluationOverlay);
      if (evaluationOverlay) {
        overlays.measurement.position.set(
          ...evaluationOverlay.measurement_position_km.map((value) => value * scale) as [number, number, number],
        );
        overlays.truth.position.set(
          ...evaluationOverlay.truth_position_km.map((value) => value * scale) as [number, number, number],
        );
      }
    }
    const focus = focusRef.current;
    if (focus) {
      focus.group.visible = Boolean(focusEvent);
      if (focusEvent) {
        const { evidence, summary, config } = focusEvent;
        const duration = Math.min(config.horizon_sim_s, Math.max(300, summary.seconds_to_tca + 150));
        const asVector = (values: [number, number, number]) =>
          new THREE.Vector3(values[0] * scale, values[1] * scale, values[2] * scale);
        const protectedStart = asVector(evidence.protected_position_km);
        const debrisStart = asVector(evidence.debris_position_km);
        const protectedVelocity = asVector(evidence.protected_velocity_km_s);
        const debrisVelocity = asVector(evidence.debris_velocity_km_s);
        focus.protectedLine.geometry.dispose();
        focus.protectedLine.geometry = new THREE.BufferGeometry().setFromPoints([
          protectedStart, protectedStart.clone().addScaledVector(protectedVelocity, duration),
        ]);
        focus.debrisLine.geometry.dispose();
        focus.debrisLine.geometry = new THREE.BufferGeometry().setFromPoints([
          debrisStart, debrisStart.clone().addScaledVector(debrisVelocity, duration),
        ]);
        const protectedTca = asVector(evidence.protected_tca_position_km);
        const debrisTca = asVector(evidence.debris_tca_position_km);
        focus.missLine.geometry.dispose();
        focus.missLine.geometry = new THREE.BufferGeometry().setFromPoints([protectedTca, debrisTca]);
        focus.missLine.computeLineDistances();
        const midpoint = protectedTca.clone().add(debrisTca).multiplyScalar(0.5);
        focus.tcaMarker.position.copy(midpoint);
        cameraTargetRef.current.copy(midpoint).multiplyScalar(0.12);
      } else {
        cameraTargetRef.current.set(0, 0, 0);
      }
    }
  }, [objects, tracks, selectedId, evaluationOverlay, focusEvent]);

  return <div ref={mountRef} className="globe-canvas" aria-hidden="true" />;
}
