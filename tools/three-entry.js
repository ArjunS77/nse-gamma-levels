// The parts of Three.js the 3D scene uses. site/vendor/three.min.js is built from this file:
//
//   npm install --ignore-scripts three@0.188.0 esbuild@0.28.2
//   npx esbuild tools/three-entry.js --bundle --minify --format=esm --target=es2022 --outfile=site/vendor/three.min.js
//
// Run it again only after changing this list. Nothing on GitHub needs npm.
export {
  AdditiveBlending, BackSide, BoxGeometry, BufferAttribute, BufferGeometry, Color, ColorManagement, CylinderGeometry,
  DoubleSide, Group, HalfFloatType, IcosahedronGeometry, InstancedBufferAttribute, InstancedMesh, LinearSRGBColorSpace,
  LineSegments, Matrix4, Mesh, PerspectiveCamera, PlaneGeometry, Points, Scene, ShaderMaterial, SphereGeometry,
  TorusGeometry, Vector2, Vector3, WebGLRenderer, WebGLRenderTarget, WireframeGeometry,
} from "three";
export { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
export { RenderPass } from "three/addons/postprocessing/RenderPass.js";
export { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
