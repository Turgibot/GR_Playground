// Interactive 3D view of a scene, its start and goals (three.js).
// Loaded lazily so the rest of the app does not pay for three.js.
// Frame: the planner's, z up. Renders on demand (no animation loop).

import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { CSS2DObject, CSS2DRenderer } from 'three/addons/renderers/CSS2DRenderer.js'
import type { GoalSet, Observation, Pose, SceneGeometry } from '../api/types'
import { usePersistentState } from '../hooks/usePersistentState'

type View = '3d' | 'top' | 'bottom'

const COLORS = {
  floor: new THREE.Color('#c9a774'),
  wall: new THREE.Color('#9aa0aa'),
  edge: '#1c2230',
  start: '#2f6fe0',
  goal: '#e8590c',
  path: '#c92a2a',
  observation: '#7048e8',
  via: '#0c8599',
  current: '#f59f00',
  plan: '#2b8a3e',
  planCurrent: '#e67700',
}

/** An observed path to draw: the full path, the observations on it, and (for detours) the via point. */
export type Track = {
  goal: string
  path: Pose[]
  observations: Observation[]
  via?: { decoy: string; pose: Pose }
}

/** What the debugger is looking at: the current observation and the plans of the current step. */
export type Focus = {
  /** Observations 1..t have been seen; t is the current one (0 or null: none yet). */
  t: number | null
  /** stale: a plan left from an earlier observation (drawn fainter). */
  plans: { key: string; poses: Pose[]; emphasis: boolean; stale?: boolean }[]
  /** Goals no longer considered (drawn faded). */
  pruned?: string[]
}

/**
 * Line segments for the creases of a triangle soup: edges with one triangle, or
 * whose triangles meet at more than `minAngleDeg`. Normals are compared up to sign,
 * so coplanar neighbours with opposite winding do not produce a line.
 */
function creaseEdges(tris: number[], minAngleDeg = 25): THREE.BufferGeometry {
  const cosMin = Math.cos((minAngleDeg * Math.PI) / 180)
  const key = (i: number) => `${tris[i].toFixed(2)},${tris[i + 1].toFixed(2)},${tris[i + 2].toFixed(2)}`
  const edges = new Map<string, { a: number; b: number; normals: THREE.Vector3[] }>()
  const va = new THREE.Vector3()
  const vb = new THREE.Vector3()
  const vc = new THREE.Vector3()
  for (let t = 0; t < tris.length; t += 9) {
    va.fromArray(tris, t)
    vb.fromArray(tris, t + 3)
    vc.fromArray(tris, t + 6)
    const n = new THREE.Vector3().subVectors(vb, va).cross(new THREE.Vector3().subVectors(vc, va)).normalize()
    for (const [i, j] of [[t, t + 3], [t + 3, t + 6], [t + 6, t]]) {
      const ki = key(i)
      const kj = key(j)
      const k = ki < kj ? `${ki}|${kj}` : `${kj}|${ki}`
      const e = edges.get(k)
      if (e) e.normals.push(n)
      else edges.set(k, { a: i, b: j, normals: [n] })
    }
  }
  const out: number[] = []
  for (const e of edges.values()) {
    let crease = e.normals.length === 1
    for (let i = 0; !crease && i < e.normals.length; i++)
      for (let j = i + 1; j < e.normals.length; j++)
        if (Math.abs(e.normals[i].dot(e.normals[j])) < cosMin) crease = true
    if (crease) out.push(...tris.slice(e.a, e.a + 3), ...tris.slice(e.b, e.b + 3))
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(out, 3))
  return g
}

type Display = { showUpper: boolean; showLower: boolean; showLabels: boolean; opacity: number }

type Handles = {
  setView: (v: View) => void
  applyDisplay: (d: Display) => void
  setTrack: (t: Track | null) => void
  setFocus: (f: Focus | null) => void
}

type Props = { geometry: SceneGeometry; goalset: GoalSet | null; track?: Track | null; focus?: Focus | null }

export default function SceneView({ geometry, goalset, track = null, focus = null }: Props) {
  const hostRef = useRef<HTMLDivElement>(null)
  const handles = useRef<Handles | null>(null)
  const [showUpper, setShowUpper] = usePersistentState('scene.showUpper', true)
  const [showLower, setShowLower] = usePersistentState('scene.showLower', true)
  const [showLabels, setShowLabels] = usePersistentState('scene.showLabels', true)
  const [opacity, setOpacity] = usePersistentState('scene.opacity', 0.85)

  // Build the scene once per geometry / goal set.
  useEffect(() => {
    const host = hostRef.current
    if (!host) return

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setPixelRatio(window.devicePixelRatio)
    host.appendChild(renderer.domElement)

    const labelRenderer = new CSS2DRenderer()
    labelRenderer.domElement.className = 'scene-labels'
    host.appendChild(labelRenderer.domElement)

    const scene = new THREE.Scene()
    const lo = new THREE.Vector3(...geometry.bounds.min)
    const hi = new THREE.Vector3(...geometry.bounds.max)
    const center = lo.clone().add(hi).multiplyScalar(0.5)
    const size = hi.clone().sub(lo).length()

    const camera = new THREE.PerspectiveCamera(40, 1, size / 500, size * 20)
    camera.up.set(0, 0, 1)

    scene.add(new THREE.HemisphereLight(0xffffff, 0x445066, 1.6))
    const sun = new THREE.DirectionalLight(0xffffff, 1.6)
    sun.position.set(0.6, -0.8, 1.5).multiplyScalar(size)
    scene.add(sun)
    const fill = new THREE.DirectionalLight(0xffffff, 0.6)
    fill.position.set(-0.5, 0.7, -1.2).multiplyScalar(size)
    scene.add(fill)

    // Environment, split into the levels above and below the slab's mid-plane.
    const lv = geometry.levels ?? { slab_top_z: 0, slab_bottom_z: 0 }
    const mid = (lv.slab_top_z + lv.slab_bottom_z) / 2
    const upperTris: number[] = []
    const lowerTris: number[] = []
    const env = geometry.environment
    for (let i = 0; i < env.length; i += 9) {
      const zc = (env[i + 2] + env[i + 5] + env[i + 8]) / 3
      ;(zc >= mid ? upperTris : lowerTris).push(...env.slice(i, i + 9))
    }

    const envMaterials: THREE.MeshStandardMaterial[] = []
    const disposables: { dispose: () => void }[] = []
    const makeLevel = (tris: number[]) => {
      const group = new THREE.Group()
      const geom = new THREE.BufferGeometry()
      geom.setAttribute('position', new THREE.Float32BufferAttribute(tris, 3))
      geom.computeVertexNormals()
      // Horizontal faces read as floor, the rest as walls.
      const normals = geom.getAttribute('normal')
      const colors = new Float32Array(normals.count * 3)
      for (let v = 0; v < normals.count; v++) {
        const c = Math.abs(normals.getZ(v)) > 0.9 ? COLORS.floor : COLORS.wall
        colors.set([c.r, c.g, c.b], v * 3)
      }
      geom.setAttribute('color', new THREE.BufferAttribute(colors, 3))
      const mat = new THREE.MeshStandardMaterial({
        vertexColors: true,
        side: THREE.DoubleSide,
        roughness: 0.9,
        metalness: 0,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      })
      envMaterials.push(mat)
      group.add(new THREE.Mesh(geom, mat))
      const edges = creaseEdges(tris)
      const edgeMat = new THREE.LineBasicMaterial({ color: COLORS.edge, transparent: true, opacity: 0.35 })
      group.add(new THREE.LineSegments(edges, edgeMat))
      disposables.push(geom, mat, edges, edgeMat)
      scene.add(group)
      return group
    }
    const upper = makeLevel(upperTris)
    const lower = makeLevel(lowerTris)

    // Robot at the start and at every goal.
    const labels: CSS2DObject[] = []
    const robots: THREE.Mesh[] = []
    const labelByName = new Map<string, HTMLElement>()
    const goalMaterial = new Map<string, THREE.MeshStandardMaterial>()
    if (goalset) {
      const robotGeom = new THREE.BufferGeometry()
      robotGeom.setAttribute('position', new THREE.Float32BufferAttribute(geometry.robot, 3))
      robotGeom.computeVertexNormals()
      disposables.push(robotGeom)
      const items = [
        { label: goalset.start.label, pose: goalset.start.pose, color: COLORS.start, kind: 'start' },
        ...goalset.goals.map((g) => ({ label: g.label, pose: g.pose, color: COLORS.goal, kind: 'goal' })),
      ]
      for (const item of items) {
        const mat = new THREE.MeshStandardMaterial({ color: item.color, roughness: 0.6 })
        disposables.push(mat)
        const mesh = new THREE.Mesh(robotGeom, mat)
        if (item.kind === 'goal') goalMaterial.set(item.label, mat)
        const [x, y, z, qx, qy, qz, qw] = item.pose
        mesh.position.set(x, y, z)
        mesh.quaternion.set(qx, qy, qz, qw)
        mesh.renderOrder = 2
        // Above the slab: upper level; below it: lower level; inside the opening: always shown.
        ;(z >= lv.slab_top_z ? upper : z <= lv.slab_bottom_z ? lower : scene).add(mesh)
        robots.push(mesh)

        const el = document.createElement('div')
        el.className = `scene-label scene-label-${item.kind}`
        el.textContent = item.label
        el.title = `${item.label}: (${x.toFixed(1)}, ${y.toFixed(1)}, ${z.toFixed(1)})`
        labelByName.set(item.label, el)
        const label = new CSS2DObject(el)
        label.position.set(0, 0, 28)
        mesh.add(label)
        labels.push(label)
      }
    }

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.copy(center)
    controls.screenSpacePanning = true

    const raycaster = new THREE.Raycaster()
    const envMeshes = [upper, lower].map((g) => g.children[0] as THREE.Mesh)
    const robotCenter = new THREE.Vector3()
    const updateOcclusion = () => {
      const blockers = envMeshes.filter((m) => m.parent?.visible && (m.material as THREE.Material).opacity >= 0.5)
      robots.forEach((robot, i) => {
        robot.getWorldPosition(robotCenter)
        const dir = robotCenter.clone().sub(camera.position)
        const dist = dir.length()
        raycaster.set(camera.position, dir.normalize())
        raycaster.far = dist - 20 // ignore hits at the robot itself
        const hidden = raycaster.intersectObjects(blockers, false).length > 0
        labels[i].element.classList.toggle('scene-label-hidden', hidden)
      })
    }

    const render = () => {
      updateOcclusion()
      renderer.render(scene, camera)
      labelRenderer.render(scene, camera)
    }
    controls.addEventListener('change', render)

    const setView = (v: View) => {
      const d = size * 0.95
      const offset =
        v === 'top'
          ? new THREE.Vector3(0, -0.001, 1)
          : v === 'bottom'
            ? new THREE.Vector3(0, -0.001, -1)
            : new THREE.Vector3(-0.45, -0.75, 0.6)
      camera.position.copy(center).add(offset.normalize().multiplyScalar(d))
      controls.target.copy(center)
      controls.update()
      render()
    }

    const resize = () => {
      const w = host.clientWidth
      const h = host.clientHeight
      if (w === 0 || h === 0) return
      renderer.setSize(w, h)
      labelRenderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      render()
    }
    const observer = new ResizeObserver(resize)
    observer.observe(host)
    resize()
    setView('3d')

    // Observed path overlay, replaced in place so the camera stays where it is.
    const trackGroup = new THREE.Group()
    scene.add(trackGroup)
    const trackLabels: CSS2DObject[] = []
    const obsMeshes: { index: number; mesh: THREE.Mesh; label: CSS2DObject }[] = []
    let labelsOn = true
    let lastFocus: Focus | null = null

    const applyDisplay = (d: Display) => {
      labelsOn = d.showLabels
      upper.visible = d.showUpper
      lower.visible = d.showLower
      for (const m of envMaterials) {
        m.transparent = d.opacity < 1
        m.opacity = d.opacity
        m.depthWrite = d.opacity >= 1
        m.needsUpdate = true
      }
      // The label renderer only checks a label's own flag, not its ancestors'.
      labels.forEach((l, i) => (l.visible = d.showLabels && (robots[i].parent?.visible ?? true)))
      for (const l of trackLabels) l.visible = d.showLabels
      render()
    }

    const clearTrack = () => {
      trackGroup.traverse((o) => {
        if (o instanceof THREE.Mesh) {
          o.geometry.dispose()
          ;(o.material as THREE.Material).dispose()
        }
      })
      for (const l of trackLabels) l.element.remove()
      trackLabels.length = 0
      obsMeshes.length = 0
      trackGroup.clear()
      labelByName.forEach((el) => el.classList.remove('scene-label-target'))
    }
    const setTrack = (t: Track | null) => {
      clearTrack()
      if (t && t.path.length >= 2) {
        const curve = new THREE.CurvePath<THREE.Vector3>()
        for (let i = 0; i + 1 < t.path.length; i++) {
          curve.add(new THREE.LineCurve3(new THREE.Vector3(...t.path[i].slice(0, 3)), new THREE.Vector3(...t.path[i + 1].slice(0, 3))))
        }
        const tube = new THREE.TubeGeometry(curve, Math.max(64, t.path.length * 16), size / 400, 6, false)
        trackGroup.add(new THREE.Mesh(tube, new THREE.MeshStandardMaterial({ color: COLORS.path, roughness: 0.5 })))

        const dot = new THREE.SphereGeometry(size / 160, 16, 12)
        for (const o of t.observations) {
          const m = new THREE.Mesh(dot.clone(), new THREE.MeshStandardMaterial({ color: COLORS.observation, roughness: 0.4 }))
          m.position.set(o.pose[0], o.pose[1], o.pose[2])
          trackGroup.add(m)
          const el = document.createElement('div')
          el.className = 'scene-label scene-label-obs'
          el.textContent = String(o.index)
          // With many observations, number every fifth (and the last); the current one always shows.
          if (t.observations.length > 20 && o.index % 5 !== 0 && o.index !== t.observations.length) {
            el.classList.add('scene-label-minor')
          }
          const l = new CSS2DObject(el)
          l.visible = labelsOn
          l.position.set(0, 0, size / 90)
          m.add(l)
          trackLabels.push(l)
          obsMeshes.push({ index: o.index, mesh: m, label: l })
        }
        dot.dispose()

        if (t.via) {
          const v = new THREE.Mesh(new THREE.OctahedronGeometry(size / 110), new THREE.MeshStandardMaterial({ color: COLORS.via }))
          v.position.set(t.via.pose[0], t.via.pose[1], t.via.pose[2])
          trackGroup.add(v)
          const el = document.createElement('div')
          el.className = 'scene-label scene-label-via'
          el.textContent = `via (near ${t.via.decoy})`
          const l = new CSS2DObject(el)
          l.visible = labelsOn
          l.position.set(0, 0, -size / 70)
          v.add(l)
          trackLabels.push(l)
        }
        labelByName.get(t.goal)?.classList.add('scene-label-target')
      }
      applyFocus(lastFocus)
    }

    // Plans of the current step, as tubes cached by key (stepping reuses them).
    const planGroup = new THREE.Group()
    scene.add(planGroup)
    const planCache = new Map<string, THREE.Mesh>()
    const planMat = new THREE.MeshStandardMaterial({ color: COLORS.plan, roughness: 0.6, transparent: true, opacity: 0.45 })
    const planMatEm = new THREE.MeshStandardMaterial({ color: COLORS.planCurrent, roughness: 0.4 })
    const planMatStale = new THREE.MeshStandardMaterial({ color: COLORS.plan, roughness: 0.6, transparent: true, opacity: 0.18 })
    disposables.push(planMat, planMatEm, planMatStale)
    const clearPlans = () => {
      planCache.forEach((m) => m.geometry.dispose())
      planCache.clear()
      planGroup.clear()
    }
    const planMesh = (key: string, poses: Pose[], emphasis: boolean, stale: boolean) => {
      const k = `${key}|${emphasis}|${stale}`
      let mesh = planCache.get(k)
      if (!mesh) {
        const curve = new THREE.CurvePath<THREE.Vector3>()
        for (let i = 0; i + 1 < poses.length; i++) {
          curve.add(new THREE.LineCurve3(new THREE.Vector3(...poses[i].slice(0, 3)), new THREE.Vector3(...poses[i + 1].slice(0, 3))))
        }
        const radius = emphasis ? size / 330 : size / 650
        const mat = emphasis ? planMatEm : stale ? planMatStale : planMat
        mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.max(32, poses.length * 12), radius, 6, false), mat)
        mesh.renderOrder = emphasis ? 3 : 1
        planCache.set(k, mesh)
        planGroup.add(mesh)
      }
      return mesh
    }

    const applyFocus = (f: Focus | null) => {
      lastFocus = f
      const t = f?.t ?? 0
      for (const { index, mesh, label } of obsMeshes) {
        const mat = mesh.material as THREE.MeshStandardMaterial
        const seen = !f || index <= t
        const current = Boolean(f) && index === t
        mat.color.set(current ? COLORS.current : COLORS.observation)
        mat.transparent = !seen
        mat.opacity = seen ? 1 : 0.3
        mesh.scale.setScalar(current ? 1.8 : 1)
        label.element.classList.toggle('scene-label-unseen', !seen)
        label.element.classList.toggle('scene-label-current', current)
      }
      const shown = new Set<THREE.Mesh>()
      for (const p of f?.plans ?? []) {
        if (p.poses.length >= 2) shown.add(planMesh(p.key, p.poses, p.emphasis, Boolean(p.stale)))
      }
      const pruned = new Set(f?.pruned ?? [])
      goalMaterial.forEach((mat, label) => {
        const out = pruned.has(label)
        mat.transparent = out
        mat.opacity = out ? 0.25 : 1
        labelByName.get(label)?.classList.toggle('scene-label-pruned', out)
      })
      planGroup.children.forEach((m) => (m.visible = shown.has(m as THREE.Mesh)))
      if (planCache.size > 400) {
        for (const [k, m] of planCache) {
          if (!shown.has(m)) {
            m.geometry.dispose()
            planGroup.remove(m)
            planCache.delete(k)
          }
        }
      }
      render()
    }

    handles.current = { setView, applyDisplay, setTrack, setFocus: applyFocus }

    return () => {
      handles.current = null
      clearTrack()
      clearPlans()
      observer.disconnect()
      controls.dispose()
      disposables.forEach((d) => d.dispose())
      renderer.dispose()
      host.removeChild(renderer.domElement)
      host.removeChild(labelRenderer.domElement)
    }
  }, [geometry, goalset])

  useEffect(() => {
    handles.current?.setTrack(track)
  }, [track, geometry, goalset])

  useEffect(() => {
    handles.current?.setFocus(focus)
  }, [focus, geometry, goalset])

  // Display options, applied without rebuilding.
  useEffect(() => {
    handles.current?.applyDisplay({ showUpper, showLower, showLabels, opacity })
  }, [showUpper, showLower, showLabels, opacity, geometry, goalset])

  return (
    <div className="scene-view">
      <div ref={hostRef} className="scene-canvas" />
      <div className="scene-controls" role="group" aria-label="Scene display">
        <div className="scene-views">
          <button type="button" onClick={() => handles.current?.setView('3d')}>3D</button>
          <button type="button" onClick={() => handles.current?.setView('top')}>Top</button>
          <button type="button" onClick={() => handles.current?.setView('bottom')}>Bottom</button>
        </div>
        <label>
          <input type="checkbox" checked={showUpper} onChange={(e) => setShowUpper(e.target.checked)} /> Upper level
        </label>
        <label>
          <input type="checkbox" checked={showLower} onChange={(e) => setShowLower(e.target.checked)} /> Lower level
        </label>
        <label>
          <input type="checkbox" checked={showLabels} onChange={(e) => setShowLabels(e.target.checked)} /> Labels
        </label>
        <label className="scene-opacity">
          Walls
          <input
            type="range"
            min={0.15}
            max={1}
            step={0.05}
            value={opacity}
            onChange={(e) => setOpacity(Number(e.target.value))}
            aria-label="Wall opacity"
          />
        </label>
      </div>
      <p className="scene-hint">Drag to rotate · right-drag or Shift-drag to pan · scroll to zoom</p>
    </div>
  )
}
