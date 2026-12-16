/**
 * WebGL2 renderer: one textured quad for the crisp wordmark + one draw call of GL_POINTS for the grains.
 *
 * Why plain WebGL2 and not three.js: the scene is a single point cloud and a single quad. three.js would add
 * ~150 kB (minified) to the landing bundle for a scene graph, materials and a camera we do not need. Two tiny
 * shader programs keep the engine under ~15 kB and the GPU work trivial (one blend pass).
 *
 * The quad shows the rasterised wordmark multiplied by a per-cell "home" mask uploaded each frame: a cell is 1
 * while its particle sits on its home pixel and drops to 0 when the particle is pushed away. The points draw the
 * displaced particles as grains, so a pushed-away region shows as a hole in the crisp letters plus a cloud of grains.
 */
import type { TextRaster } from "./sampler";

const POINT_VS = `#version 300 es
in vec2 a_pos;
in float a_alpha;
uniform vec2 u_view;
uniform float u_dpr;
uniform float u_size;
out float v_alpha;
void main() {
  vec2 clip = (a_pos / u_view) * 2.0 - 1.0;
  gl_Position = vec4(clip.x, -clip.y, 0.0, 1.0);
  gl_PointSize = a_alpha > 0.004 ? u_size * u_dpr : 0.0;
  v_alpha = a_alpha;
}`;

const POINT_FS = `#version 300 es
precision mediump float;
in float v_alpha;
uniform vec3 u_color;
uniform float u_opacity;
out vec4 o;
void main() {
  float a = v_alpha * u_opacity;
  o = vec4(u_color * a, a);
}`;

const QUAD_VS = `#version 300 es
in vec2 a_corner;
uniform vec4 u_rect; // x, y, w, h in CSS px
uniform vec2 u_view;
out vec2 v_uv;
void main() {
  vec2 p = u_rect.xy + a_corner * u_rect.zw;
  vec2 clip = (p / u_view) * 2.0 - 1.0;
  gl_Position = vec4(clip.x, -clip.y, 0.0, 1.0);
  v_uv = a_corner;
}`;

const QUAD_FS = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_text;
uniform sampler2D u_mask;
uniform vec2 u_maskScale;
uniform vec3 u_color;
uniform float u_opacity;
uniform float u_tick;
uniform float u_grain;
uniform float u_grainStrength;
out vec4 o;
void main() {
  float a = texture(u_text, v_uv).a * texture(u_mask, v_uv * u_maskScale).r * u_opacity;
  // Rest grain: a sparse speckle of lighter device pixels, re-rolled every tick.
  vec2 p = floor(gl_FragCoord.xy) + vec2(u_tick * 13.0, u_tick * 7.0);
  float h = fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
  a *= 1.0 - u_grainStrength * step(1.0 - u_grain, h);
  o = vec4(u_color * a, a);
}`;

function compile(gl: WebGL2RenderingContext, type: number, src: string): WebGLShader {
  const s = gl.createShader(type);
  if (!s) throw new Error("createShader failed");
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader compile failed");
  return s;
}

function link(gl: WebGL2RenderingContext, vs: string, fs: string): WebGLProgram {
  const p = gl.createProgram();
  if (!p) throw new Error("createProgram failed");
  gl.attachShader(p, compile(gl, gl.VERTEX_SHADER, vs));
  gl.attachShader(p, compile(gl, gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? "program link failed");
  return p;
}

export interface FrameParams {
  viewW: number;
  viewH: number;
  dpr: number;
  grainSize: number;
  color: [number, number, number];
  /** Opacity of the crisp quad (0 hides it). */
  quadOpacity: number;
  /** Opacity of all grains. */
  pointOpacity: number;
  /** Rest grain on the letters: tick (changes re-roll the speckle), share of speck pixels (0 = off), strength. */
  grainTick: number;
  grainDensity: number;
  grainStrength: number;
}

export class Renderer {
  private gl: WebGL2RenderingContext;
  private pointProg: WebGLProgram;
  private quadProg: WebGLProgram;
  private pointVao: WebGLVertexArrayObject;
  private quadVao: WebGLVertexArrayObject;
  private pointBuf: WebGLBuffer;
  private textTex: WebGLTexture;
  private maskTex: WebGLTexture;
  private count = 0;
  private maskW = 1;
  private maskH = 1;
  private maskScale: [number, number] = [1, 1];
  private rect: [number, number, number, number] = [0, 0, 0, 0];
  private uni: Record<string, WebGLUniformLocation | null> = {};

  constructor(private canvas: HTMLCanvasElement) {
    const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.pointProg = link(gl, POINT_VS, POINT_FS);
    this.quadProg = link(gl, QUAD_VS, QUAD_FS);
    for (const n of ["u_view", "u_dpr", "u_size", "u_color", "u_opacity"]) this.uni["p" + n] = gl.getUniformLocation(this.pointProg, n);
    for (const n of ["u_rect", "u_view", "u_text", "u_mask", "u_maskScale", "u_color", "u_opacity", "u_tick", "u_grain", "u_grainStrength"]) this.uni["q" + n] = gl.getUniformLocation(this.quadProg, n);

    this.pointBuf = gl.createBuffer()!;
    this.pointVao = gl.createVertexArray()!;
    gl.bindVertexArray(this.pointVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.pointBuf);
    const aPos = gl.getAttribLocation(this.pointProg, "a_pos");
    const aAlpha = gl.getAttribLocation(this.pointProg, "a_alpha");
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 12, 0);
    gl.enableVertexAttribArray(aAlpha);
    gl.vertexAttribPointer(aAlpha, 1, gl.FLOAT, false, 12, 8);

    this.quadVao = gl.createVertexArray()!;
    gl.bindVertexArray(this.quadVao);
    const qb = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, qb);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
    const aCorner = gl.getAttribLocation(this.quadProg, "a_corner");
    gl.enableVertexAttribArray(aCorner);
    gl.vertexAttribPointer(aCorner, 2, gl.FLOAT, false, 0, 0);
    gl.bindVertexArray(null);

    this.textTex = gl.createTexture()!;
    this.maskTex = gl.createTexture()!;
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  resize(cssW: number, cssH: number, dpr: number): void {
    const w = Math.round(cssW * dpr);
    const h = Math.round(cssH * dpr);
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
    this.gl.viewport(0, 0, w, h);
  }

  /** Upload the wordmark bitmap and size the mask grid. */
  setText(r: TextRaster, gridW: number, gridH: number, stride: number): void {
    const gl = this.gl;
    gl.bindTexture(gl.TEXTURE_2D, this.textTex);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, r.canvas);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

    this.maskW = gridW;
    this.maskH = gridH;
    gl.bindTexture(gl.TEXTURE_2D, this.maskTex);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, gridW, gridH, 0, gl.RED, gl.UNSIGNED_BYTE, new Uint8Array(gridW * gridH));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    this.maskScale = [r.width / (gridW * stride), r.height / (gridH * stride)];
    this.rect = [r.left, r.top, r.width / r.dpr, r.height / r.dpr];
  }

  /** Allocate the point buffer for `count` particles (x, y, alpha each). */
  setCount(count: number): void {
    const gl = this.gl;
    this.count = count;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.pointBuf);
    gl.bufferData(gl.ARRAY_BUFFER, count * 12, gl.DYNAMIC_DRAW);
  }

  upload(points: Float32Array, mask: Uint8Array): void {
    const gl = this.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.pointBuf);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, points, 0, this.count * 3);
    gl.bindTexture(gl.TEXTURE_2D, this.maskTex);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, this.maskW, this.maskH, gl.RED, gl.UNSIGNED_BYTE, mask);
  }

  draw(f: FrameParams): void {
    const gl = this.gl;
    const u = this.uni;
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);

    if (f.quadOpacity > 0.001) {
      gl.useProgram(this.quadProg);
      gl.uniform4f(u.qu_rect, ...this.rect);
      gl.uniform2f(u.qu_view, f.viewW, f.viewH);
      gl.uniform2f(u.qu_maskScale, ...this.maskScale);
      gl.uniform3f(u.qu_color, ...f.color);
      gl.uniform1f(u.qu_opacity, f.quadOpacity);
      gl.uniform1f(u.qu_tick, f.grainTick);
      gl.uniform1f(u.qu_grain, f.grainDensity);
      gl.uniform1f(u.qu_grainStrength, f.grainStrength);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.textTex);
      gl.uniform1i(u.qu_text, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, this.maskTex);
      gl.uniform1i(u.qu_mask, 1);
      gl.bindVertexArray(this.quadVao);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }

    if (f.pointOpacity > 0.001 && this.count > 0) {
      gl.useProgram(this.pointProg);
      gl.uniform2f(u.pu_view, f.viewW, f.viewH);
      gl.uniform1f(u.pu_dpr, f.dpr);
      gl.uniform1f(u.pu_size, f.grainSize);
      gl.uniform3f(u.pu_color, ...f.color);
      gl.uniform1f(u.pu_opacity, f.pointOpacity);
      gl.bindVertexArray(this.pointVao);
      gl.drawArrays(gl.POINTS, 0, this.count);
    }
    gl.bindVertexArray(null);
  }

  clear(): void {
    this.gl.clearColor(0, 0, 0, 0);
    this.gl.clear(this.gl.COLOR_BUFFER_BIT);
  }

  dispose(): void {
    const gl = this.gl;
    gl.deleteProgram(this.pointProg);
    gl.deleteProgram(this.quadProg);
    gl.deleteBuffer(this.pointBuf);
    gl.deleteTexture(this.textTex);
    gl.deleteTexture(this.maskTex);
    gl.deleteVertexArray(this.pointVao);
    gl.deleteVertexArray(this.quadVao);
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  }
}
