"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import type { ConjunctionDetail, EvaluationOverlay, ObjectKind, SpaceObject, TrackSummary } from "@/lib/scenario";

const EARTH_RADIUS_KM = 6371;
const GLOBE_RADIUS = 2.35;
const MARKER_STYLE: Record<ObjectKind, { color: number; glow: string; radius: number; halo: number }> = {
  protected: { color: 0x65dce6, glow: "101, 220, 230", radius: 0.055, halo: 0.28 },
  debris: { color: 0xb2bec4, glow: "178, 190, 196", radius: 0.03, halo: 0.13 },
  hazardous: { color: 0xffbd73, glow: "255, 189, 115", radius: 0.058, halo: 0.3 },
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
    new THREE.MeshBasicMaterial({ color: style.color, depthTest: true, depthWrite: false }),
  );
  dot.renderOrder = 20;
  group.add(dot);

  const halo = new THREE.Sprite(new THREE.SpriteMaterial({
    map: haloTexture,
    transparent: true,
    opacity: object.kind === "debris" ? 0.45 : 0.72,
    depthTest: true,
    depthWrite: false,
  }));
  halo.renderOrder = 18;
  halo.scale.set(style.halo, style.halo, 1);
  group.add(halo);

  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(style.radius + 0.095, 0.008, 6, 32),
    new THREE.MeshBasicMaterial({ color: style.color, depthTest: true, depthWrite: false }),
  );
  ring.renderOrder = 21;
  ring.visible = false;
  group.add(ring);
  const uncertainty = new THREE.Mesh(
    new THREE.SphereGeometry(1, 24, 12),
    new THREE.MeshBasicMaterial({
      color: 0x65dce6, wireframe: true, transparent: true, opacity: 0.2,
      depthTest: true, depthWrite: false,
    }),
  );
  uncertainty.renderOrder = 17;
  uncertainty.visible = false;
  group.add(uncertainty);
  return { group, halo, ring, uncertainty, baseHalo: style.halo };
}

export function GlobeScene({ objects, tracks, selectedId, evaluationOverlay, focusEvent }: GlobeSceneProps) {
  const mountRef = useRef<HTMLDivElement>(null);
  const earthDiscRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const markersRef = useRef<Map<string, Marker>>(new Map());
  const trajectoriesRef = useRef<Map<string, THREE.Line>>(new Map());
  const haloTexturesRef = useRef<Map<ObjectKind, THREE.Texture>>(new Map());
  const labelsRef = useRef<Map<string, HTMLDivElement>>(new Map());
  const overlaysRef = useRef<{ measurement: THREE.Mesh; truth: THREE.Mesh } | null>(null);
  const focusRef = useRef<{
    group: THREE.Group;
    protectedLine: THREE.Line;
    debrisLine: THREE.Line;
    missLine: THREE.Line;
    tcaMarker: THREE.Mesh;
  } | null>(null);

  useEffect(() => {
    const mount = mountRef.current;
    const earthDisc = earthDiscRef.current;
    if (!mount || !earthDisc) return;

    const scene = new THREE.Scene();
    sceneRef.current = scene;
    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    mount.appendChild(renderer.domElement);

    // Let the photo supply the color while the sphere hides objects behind Earth.
    const globe = new THREE.Mesh(
      new THREE.SphereGeometry(GLOBE_RADIUS, 96, 64),
      new THREE.MeshBasicMaterial({ colorWrite: false }),
    );
    scene.add(globe);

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
      new THREE.LineBasicMaterial({ color: 0x65dce6, transparent: true, opacity: 0.82, depthTest: true }),
    );
    const debrisLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineBasicMaterial({ color: 0xffbd73, transparent: true, opacity: 0.88, depthTest: true }),
    );
    const missLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineDashedMaterial({ color: 0xffffff, dashSize: 0.04, gapSize: 0.025, depthTest: true }),
    );
    const tcaMarker = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.08),
      new THREE.MeshBasicMaterial({ color: 0xffffff, depthTest: true, depthWrite: false }),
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
      const discDiameter = earthDisc.getBoundingClientRect().width;
      if (!width || !height || !discDiameter) return;
      camera.aspect = width / height;
      // Match the apparent radius of a perspective sphere to the photo's limb.
      const tanHalfFov = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
      camera.position.z = GLOBE_RADIUS * Math.hypot(1, height / (discDiameter * tanHalfFov));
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
      renderer.render(scene, camera);
      for (const [objectId, label] of labelsRef.current) {
        const marker = markersRef.current.get(objectId);
        if (!marker?.group.visible) { label.hidden = true; continue; }
        const point = marker.group.position.clone();
        const projected = point.clone().project(camera);
        const ray = new THREE.Raycaster(camera.position, point.clone().sub(camera.position).normalize(), 0, camera.position.distanceTo(point) - 0.05);
        const obscured = ray.intersectObject(globe).length > 0;
        label.hidden = obscured || projected.z < -1 || projected.z > 1 || Math.abs(projected.x) > 0.9 || Math.abs(projected.y) > 0.86;
        if (!label.hidden) {
          const x = (projected.x * 0.5 + 0.5) * mount.clientWidth;
          label.classList.toggle("align-left", mount.clientWidth - x < 160);
          label.style.left = `${x}px`;
          label.style.top = `${(-projected.y * 0.5 + 0.5) * mount.clientHeight}px`;
        }
      }
    };
    frame = window.requestAnimationFrame(animate);

    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      sceneRef.current = null;
      overlaysRef.current = null;
      focusRef.current = null;
      markersRef.current.clear();
      labelsRef.current.forEach((label) => label.remove());
      labelsRef.current.clear();
      trajectoriesRef.current.clear();
      scene.traverse((object) => {
        if (object instanceof THREE.Mesh || object instanceof THREE.Line || object instanceof THREE.Points || object instanceof THREE.Sprite) {
          object.geometry?.dispose();
          const materials = Array.isArray(object.material) ? object.material : [object.material];
          materials.forEach((material) => material.dispose());
        }
      });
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
    const mount = mountRef.current;
    labelsRef.current.forEach((label) => label.remove());
    labelsRef.current.clear();
    if (mount) {
      const visibleIds = focusEvent
        ? [focusEvent.summary.protected_id, focusEvent.summary.debris_id]
        : [selectedId];
      for (const objectId of visibleIds) {
        const object = objects.find((candidate) => candidate.object_id === objectId);
        if (!object) continue;
        const label = document.createElement("div");
        label.className = `globe-object-label kind-${object.kind}`;
        const name = document.createElement("strong");
        name.textContent = object.object_id;
        const kind = document.createElement("small");
        kind.textContent = object.kind === "protected" ? "PROTECTED SATELLITE" : object.kind === "hazardous" ? "DEBRIS OBJECT" : "DEBRIS TRACK";
        label.append(name, kind);
        label.hidden = true;
        mount.appendChild(label);
        labelsRef.current.set(objectId, label);
      }
    }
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
        const color = object.kind === "hazardous" ? 0xffbd73 : object.kind === "protected" ? 0x65dce6 : 0x7694a2;
        trajectory = new THREE.Line(
          new THREE.BufferGeometry(),
          new THREE.LineBasicMaterial({
            color,
            transparent: true,
            opacity: object.kind === "debris" ? 0.12 : 0.6,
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
    for (const [objectId, trajectory] of trajectoriesRef.current) {
      trajectory.visible = visibleObjectIds.has(objectId) && (focusEvent
        ? objectId === focusEvent.summary.protected_id || objectId === focusEvent.summary.debris_id
        : objectId === selectedId);
    }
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
        focus.tcaMarker.position.copy(protectedTca).add(debrisTca).multiplyScalar(0.5);
      }
    }
  }, [objects, tracks, selectedId, evaluationOverlay, focusEvent]);

  return (
    <div className="globe-scene" aria-hidden="true">
      <div ref={earthDiscRef} className="earth-photo-disc" />
      <div ref={mountRef} className="globe-canvas" data-pair-focus={Boolean(focusEvent)} />
    </div>
  );
}
