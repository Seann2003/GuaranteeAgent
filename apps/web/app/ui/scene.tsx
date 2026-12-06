"use client";

import { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Line, OrbitControls } from "@react-three/drei";
import { MathUtils, QuadraticBezierCurve3, Vector3, type Group, type Mesh } from "three";
import type { Activity, Agent, Edge } from "./model";

type Props = {
  agents: Agent[]; edges: Edge[]; active?: Activity; defaults: (string | null)[];
  playing: boolean; inspect: (id: string) => void;
};

const vault = new Vector3(0, 0.42, 0);

function arc(from: Vector3, to: Vector3, height: number) {
  const middle = from.clone().lerp(to, 0.5);
  middle.y += height;
  return new QuadraticBezierCurve3(from, middle, to);
}

function AgentNode({ agent, at, defaulted, activity, peer, playing, inspect }: {
  agent: Agent; at: Vector3; defaulted: boolean; activity?: Activity; peer?: Vector3;
  playing: boolean; inspect: (id: string) => void;
}) {
  const body = useRef<Group>(null);
  const motion = useRef({ phase: 0, seq: 0, age: 0 });
  const tone = defaulted ? "#ff786f" : "#63e9c6";
  const locked = BigInt(agent.collateralLockedBaseUnits) > 0n;
  const direction = useMemo(() => peer ? peer.clone().sub(at).setY(0).normalize() : null, [at, peer]);

  useFrame((_, delta) => {
    if (!playing || !body.current) return;
    const state = motion.current;
    state.phase += delta;
    if (state.seq !== (activity?.seq ?? 0)) {
      state.seq = activity?.seq ?? 0;
      state.age = 0;
    }
    state.age += delta;
    const reaction = activity ? Math.sin(Math.min(state.age / 0.62, 1) * Math.PI) : 0;
    const reach = direction && !defaulted ? reaction * 0.42 : 0;
    body.current.position.set(
      (direction?.x ?? 0) * reach,
      defaulted ? -0.06 : 0.06 + 0.07 * Math.sin(state.phase * 3.6 + at.x) + 0.21 * reaction,
      (direction?.z ?? 0) * reach,
    );
    body.current.rotation.y = MathUtils.damp(
      body.current.rotation.y, direction ? Math.atan2(direction.x, direction.z) : 0, 12, delta,
    );
    body.current.rotation.z = defaulted ? -0.29 : reaction * 0.16;
  });

  return <group position={[at.x, 0, at.z]} onClick={event => { event.stopPropagation(); inspect(agent.id); }}>
    <mesh position={[0, 0.14, 0]}><cylinderGeometry args={[0.55, 0.63, 0.24, 36]} /><meshStandardMaterial color="#244563" /></mesh>
    <mesh position={[0, 0.27, 0]}><cylinderGeometry args={[0.54, 0.54, 0.04, 36]} /><meshStandardMaterial color={locked ? "#8e7cff" : tone} /></mesh>
    <group ref={body}>
      <mesh position={[0, 0.68, 0]}><capsuleGeometry args={[0.24, 0.34, 8, 20]} />
        <meshStandardMaterial color={tone} emissive={tone} emissiveIntensity={activity ? 0.5 : 0.12} metalness={0.32} roughness={0.29} /></mesh>
      {[-0.085, 0.085].map(x => <mesh position={[x, 0.79, 0.211]} key={x}>
        <sphereGeometry args={[0.033, 10, 8]} /><meshBasicMaterial color="#10202a" /></mesh>)}
      {defaulted && [-1, 1].map(sign => <mesh key={sign} position={[0, 1.23, 0]} rotation={[0, 0, sign * Math.PI / 4]}>
        <boxGeometry args={[0.37, 0.075, 0.075]} /><meshBasicMaterial color={tone} /></mesh>)}
    </group>
  </group>;
}

function Pulse({ curve, kind, playing }: { curve: QuadraticBezierCurve3; kind: string; playing: boolean }) {
  const mesh = useRef<Mesh>(null);
  const progress = useRef(0);
  useFrame((_, delta) => {
    if (playing && mesh.current) {
      progress.current = Math.min(1, progress.current + delta / 0.58);
      mesh.current.position.copy(curve.getPointAt(progress.current));
    }
  });
  const color = kind === "GUARANTEE_CLAIMED" ? "#ffae65" : kind === "DEPENDENCY_COST" ? "#fc776c" : "#bcaaff";
  return <><Line points={curve.getPoints(24)} color={color} lineWidth={2.6} transparent opacity={0.75} />
    <mesh ref={mesh} position={curve.getPointAt(0.5)}><octahedronGeometry args={[0.14]} /><meshBasicMaterial color={color} /></mesh></>;
}

function DefaultRipple({ at, playing }: { at: Vector3; playing: boolean }) {
  const ring = useRef<Mesh>(null);
  const age = useRef(0);
  useFrame((_, delta) => {
    if (playing && ring.current) {
      age.current = Math.min(1, age.current + delta / 0.65);
      ring.current.scale.setScalar(0.78 + age.current * 1.35);
    }
  });
  return <mesh ref={ring} position={[at.x, 0.04, at.z]} rotation={[-Math.PI / 2, 0, 0]}>
    <ringGeometry args={[0.69, 0.76, 48]} /><meshBasicMaterial color="#ff786f" transparent opacity={0.82} />
  </mesh>;
}

export default function Scene({ agents, edges, active, defaults, playing, inspect }: Props) {
  const positions = useMemo(() => new Map(agents.map((agent, i) => {
    const angle = i * Math.PI * 2 / agents.length + Math.PI / 6;
    return [agent.id, new Vector3(3.35 * Math.cos(angle), 0.41, 3.35 * Math.sin(angle))];
  })), [agents]);
  const kinds = ["LOAN_FUNDED", "REPAYMENT_RECEIVED", "GUARANTEE_CLAIMED", "DEPENDENCY_COST"];
  const pulse = active && kinds.includes(active.type) ? arc(
    positions.get(active.fromAgentId ?? "") ?? vault, positions.get(active.toAgentId ?? "") ?? vault, 0.92,
  ) : null;

  return <Canvas camera={{ position: [7.4, 7.7, 9], fov: 38 }} dpr={[1, 1.5]}
    frameloop={playing ? "always" : "demand"} aria-label="Three-dimensional agent network"
    fallback={<p>WebGL could not start. Select the table view.</p>}>
    <color attach="background" args={["#0b1521"]} />
    <ambientLight intensity={1.3} /><directionalLight position={[2, 7, 5]} intensity={2.4} color="#c7e3ff" />
    <gridHelper args={[13, 26, "#274c60", "#1b2e40"]} position={[0, -0.045, 0]} />
    <OrbitControls makeDefault enablePan={false} minDistance={7} maxDistance={16} minPolarAngle={0.25} maxPolarAngle={1.28} />
    <group onClick={event => { event.stopPropagation(); inspect("vault"); }}>
      <mesh position={[0, 0.22, 0]}><cylinderGeometry args={[0.81, 1.0, 0.41, 8]} /><meshStandardMaterial color="#2a355e" /></mesh>
      <mesh position={[0, 0.55, 0]} rotation={[0, Math.PI / 4, 0]}><boxGeometry args={[0.94, 0.64, 0.94]} />
        <meshStandardMaterial color="#8673ed" metalness={0.5} roughness={0.35} /></mesh>
      <mesh position={[0, 1.04, 0]}><octahedronGeometry args={[0.19]} /><meshBasicMaterial color="#cfbcff" /></mesh>
    </group>
    {edges.map((edge, index) => {
      const from = positions.get(edge.fromAgentId), to = positions.get(edge.toAgentId);
      if (!from || !to) return null;
      const dependency = edge.type === "dependency";
      const tone = dependency ? "#8797a7" : "#53a7fc";
      const curve = arc(from, to, dependency ? 0.28 : 0.8);
      const direction = curve.getTangent(0.8).normalize();
      return <group key={index}>
        <Line points={curve.getPoints(24)} color={tone}
          lineWidth={dependency ? 1 : Math.min(3.1, 1 + Number(BigInt(edge.amountBaseUnits) / 60_000_000n))}
          dashed={dependency} dashSize={0.14} gapSize={0.09} transparent opacity={0.65} />
        <mesh position={curve.getPoint(0.8)}
          onUpdate={object => object.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), direction)}>
          <coneGeometry args={[0.065, 0.16, 7]} /><meshBasicMaterial color={tone} /></mesh>
      </group>;
    })}
    {agents.map(agent => {
      const outgoing = active?.fromAgentId === agent.id;
      const incoming = active?.toAgentId === agent.id;
      const other = outgoing ? active?.toAgentId : active?.fromAgentId;
      return <AgentNode key={agent.id} agent={agent} at={positions.get(agent.id)!} defaulted={defaults.includes(agent.id)}
        activity={incoming || outgoing ? active : undefined} playing={playing}
        peer={pulse && (incoming || outgoing) ? positions.get(other ?? "") ?? vault : undefined} inspect={inspect} />;
    })}
    {pulse && active && <Pulse curve={pulse} kind={active.type} playing={playing} key={active.seq} />}
    {active?.type === "AGENT_DEFAULTED" && active.fromAgentId && positions.has(active.fromAgentId) &&
      <DefaultRipple at={positions.get(active.fromAgentId)!} playing={playing} key={active.seq} />}
  </Canvas>;
}
