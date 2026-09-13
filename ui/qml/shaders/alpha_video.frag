// alpha_video.frag — vídeo con transparencia sobre H.264.
//
// El H.264 no lleva alfa, así que el vídeo viene en dos mitades: a la
// izquierda el color (premultiplicado), a la derecha el alfa en gris. Se
// compila a .qsb con:  qsb --qt6 -o alpha_video.frag.qsb alpha_video.frag
#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
};

layout(binding = 1) uniform sampler2D source;

void main() {
    // Un pelo hacia dentro: en la costura el filtrado mezclaría las mitades.
    vec2 uv = vec2(clamp(qt_TexCoord0.x, 0.002, 0.998) * 0.5, qt_TexCoord0.y);
    vec3 rgb = texture(source, uv).rgb;
    float a = texture(source, uv + vec2(0.5, 0.0)).r;
    // El ruido de compresión cerca del negro no debe dejar un velo.
    a = clamp((a - 0.03) / 0.95, 0.0, 1.0);
    // Premultiplicado válido: el color nunca pasa del alfa (sangrado de croma).
    rgb = min(rgb, vec3(a));
    fragColor = vec4(rgb, a) * qt_Opacity;
}
