// The subset of desktop OpenGL 2.1 plus framebuffers that the Cubism Framework
// calls. Entry points are resolved at run time, so the bridge links no GL or
// GLEW library and the same source builds on every desktop system.
#pragma once

#include <cstddef>

#if defined(_WIN32) && !defined(APIENTRY)
#define APIENTRY __stdcall
#elif !defined(APIENTRY)
#define APIENTRY
#endif

typedef unsigned int GLenum;
typedef unsigned char GLboolean;
typedef unsigned int GLbitfield;
typedef int GLint;
typedef int GLsizei;
typedef unsigned int GLuint;
typedef float GLfloat;
typedef char GLchar;
typedef unsigned char GLubyte;
typedef void GLvoid;
typedef std::ptrdiff_t GLsizeiptr;

#define GL_FALSE 0
#define GL_TRUE 1
#define GL_ZERO 0
#define GL_ONE 1
#define GL_NO_ERROR 0
#define GL_TRIANGLES 0x0004
#define GL_ONE_MINUS_SRC_COLOR 0x0301
#define GL_ONE_MINUS_SRC_ALPHA 0x0303
#define GL_DST_COLOR 0x0306
#define GL_CCW 0x0901
#define GL_CULL_FACE 0x0B44
#define GL_FRONT_FACE 0x0B46
#define GL_DEPTH_TEST 0x0B71
#define GL_STENCIL_TEST 0x0B90
#define GL_VIEWPORT 0x0BA2
#define GL_BLEND 0x0BE2
#define GL_SCISSOR_TEST 0x0C11
#define GL_COLOR_WRITEMASK 0x0C23
#define GL_TEXTURE_2D 0x0DE1
#define GL_UNSIGNED_BYTE 0x1401
#define GL_UNSIGNED_SHORT 0x1403
#define GL_FLOAT 0x1406
#define GL_RGBA 0x1908
#define GL_NEAREST 0x2600
#define GL_LINEAR 0x2601
#define GL_LINEAR_MIPMAP_LINEAR 0x2703
#define GL_TEXTURE_MAG_FILTER 0x2800
#define GL_TEXTURE_MIN_FILTER 0x2801
#define GL_TEXTURE_WRAP_S 0x2802
#define GL_TEXTURE_WRAP_T 0x2803
#define GL_REPEAT 0x2901
#define GL_COLOR_BUFFER_BIT 0x00004000
#define GL_TEXTURE_BINDING_2D 0x8069
#define GL_BLEND_DST_RGB 0x80C8
#define GL_BLEND_SRC_RGB 0x80C9
#define GL_BLEND_DST_ALPHA 0x80CA
#define GL_BLEND_SRC_ALPHA 0x80CB
#define GL_CLAMP_TO_EDGE 0x812F
#define GL_TEXTURE0 0x84C0
#define GL_TEXTURE1 0x84C1
#define GL_TEXTURE2 0x84C2
#define GL_ACTIVE_TEXTURE 0x84E0
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
#define GL_VERTEX_ATTRIB_ARRAY_ENABLED 0x8622
#define GL_ARRAY_BUFFER 0x8892
#define GL_ELEMENT_ARRAY_BUFFER 0x8893
#define GL_ARRAY_BUFFER_BINDING 0x8894
#define GL_ELEMENT_ARRAY_BUFFER_BINDING 0x8895
#define GL_FRAGMENT_SHADER 0x8B30
#define GL_VERTEX_SHADER 0x8B31
#define GL_COMPILE_STATUS 0x8B81
#define GL_LINK_STATUS 0x8B82
#define GL_VALIDATE_STATUS 0x8B83
#define GL_INFO_LOG_LENGTH 0x8B84
#define GL_CURRENT_PROGRAM 0x8B8D
#define GL_FRAMEBUFFER_BINDING 0x8CA6
#define GL_READ_FRAMEBUFFER 0x8CA8
#define GL_DRAW_FRAMEBUFFER 0x8CA9
#define GL_COLOR_ATTACHMENT0 0x8CE0
#define GL_FRAMEBUFFER 0x8D40

// clang-format off
#define FLET_GL(X) \
    X(void, ActiveTexture, (GLenum)) \
    X(void, AttachShader, (GLuint, GLuint)) \
    X(void, BindBuffer, (GLenum, GLuint)) \
    X(void, BindFramebuffer, (GLenum, GLuint)) \
    X(void, BindTexture, (GLenum, GLuint)) \
    X(void, BlendFuncSeparate, (GLenum, GLenum, GLenum, GLenum)) \
    X(void, BlitFramebuffer, (GLint, GLint, GLint, GLint, GLint, GLint, GLint, GLint, GLbitfield, GLenum)) \
    X(void, Clear, (GLbitfield)) \
    X(void, ClearColor, (GLfloat, GLfloat, GLfloat, GLfloat)) \
    X(void, ColorMask, (GLboolean, GLboolean, GLboolean, GLboolean)) \
    X(void, CompileShader, (GLuint)) \
    X(GLuint, CreateProgram, ()) \
    X(GLuint, CreateShader, (GLenum)) \
    X(void, DeleteFramebuffers, (GLsizei, const GLuint*)) \
    X(void, DeleteProgram, (GLuint)) \
    X(void, DeleteShader, (GLuint)) \
    X(void, DeleteTextures, (GLsizei, const GLuint*)) \
    X(void, DetachShader, (GLuint, GLuint)) \
    X(void, Disable, (GLenum)) \
    X(void, DisableVertexAttribArray, (GLuint)) \
    X(void, DrawElements, (GLenum, GLsizei, GLenum, const void*)) \
    X(void, Enable, (GLenum)) \
    X(void, EnableVertexAttribArray, (GLuint)) \
    X(void, FramebufferTexture2D, (GLenum, GLenum, GLenum, GLuint, GLint)) \
    X(void, FrontFace, (GLenum)) \
    X(void, GenFramebuffers, (GLsizei, GLuint*)) \
    X(void, GenTextures, (GLsizei, GLuint*)) \
    X(GLint, GetAttribLocation, (GLuint, const GLchar*)) \
    X(void, GetBooleanv, (GLenum, GLboolean*)) \
    X(GLenum, GetError, ()) \
    X(void, GetIntegerv, (GLenum, GLint*)) \
    X(void, GetProgramInfoLog, (GLuint, GLsizei, GLsizei*, GLchar*)) \
    X(void, GetProgramiv, (GLuint, GLenum, GLint*)) \
    X(void, GetShaderInfoLog, (GLuint, GLsizei, GLsizei*, GLchar*)) \
    X(void, GetShaderiv, (GLuint, GLenum, GLint*)) \
    X(GLint, GetUniformLocation, (GLuint, const GLchar*)) \
    X(void, GetVertexAttribiv, (GLuint, GLenum, GLint*)) \
    X(GLboolean, IsEnabled, (GLenum)) \
    X(void, LinkProgram, (GLuint)) \
    X(void, ShaderSource, (GLuint, GLsizei, const GLchar* const*, const GLint*)) \
    X(void, TexImage2D, (GLenum, GLint, GLint, GLsizei, GLsizei, GLint, GLenum, GLenum, const void*)) \
    X(void, TexParameterf, (GLenum, GLenum, GLfloat)) \
    X(void, TexParameteri, (GLenum, GLenum, GLint)) \
    X(void, Uniform1f, (GLint, GLfloat)) \
    X(void, Uniform1i, (GLint, GLint)) \
    X(void, Uniform4f, (GLint, GLfloat, GLfloat, GLfloat, GLfloat)) \
    X(void, UniformMatrix4fv, (GLint, GLsizei, GLboolean, const GLfloat*)) \
    X(void, UseProgram, (GLuint)) \
    X(void, ValidateProgram, (GLuint)) \
    X(void, VertexAttribPointer, (GLuint, GLint, GLenum, GLboolean, GLsizei, const void*)) \
    X(void, Viewport, (GLint, GLint, GLsizei, GLsizei))

#define FLET_GL_DECLARE(R, NAME, ARGS) extern "C" R(APIENTRY* fletgl##NAME) ARGS;
FLET_GL(FLET_GL_DECLARE)
#undef FLET_GL_DECLARE

#define glActiveTexture fletglActiveTexture
#define glAttachShader fletglAttachShader
#define glBindBuffer fletglBindBuffer
#define glBindFramebuffer fletglBindFramebuffer
#define glBindTexture fletglBindTexture
#define glBlendFuncSeparate fletglBlendFuncSeparate
#define glBlitFramebuffer fletglBlitFramebuffer
#define glClear fletglClear
#define glClearColor fletglClearColor
#define glColorMask fletglColorMask
#define glCompileShader fletglCompileShader
#define glCreateProgram fletglCreateProgram
#define glCreateShader fletglCreateShader
#define glDeleteFramebuffers fletglDeleteFramebuffers
#define glDeleteProgram fletglDeleteProgram
#define glDeleteShader fletglDeleteShader
#define glDeleteTextures fletglDeleteTextures
#define glDetachShader fletglDetachShader
#define glDisable fletglDisable
#define glDisableVertexAttribArray fletglDisableVertexAttribArray
#define glDrawElements fletglDrawElements
#define glEnable fletglEnable
#define glEnableVertexAttribArray fletglEnableVertexAttribArray
#define glFramebufferTexture2D fletglFramebufferTexture2D
#define glFrontFace fletglFrontFace
#define glGenFramebuffers fletglGenFramebuffers
#define glGenTextures fletglGenTextures
#define glGetAttribLocation fletglGetAttribLocation
#define glGetBooleanv fletglGetBooleanv
#define glGetError fletglGetError
#define glGetIntegerv fletglGetIntegerv
#define glGetProgramInfoLog fletglGetProgramInfoLog
#define glGetProgramiv fletglGetProgramiv
#define glGetShaderInfoLog fletglGetShaderInfoLog
#define glGetShaderiv fletglGetShaderiv
#define glGetUniformLocation fletglGetUniformLocation
#define glGetVertexAttribiv fletglGetVertexAttribiv
#define glIsEnabled fletglIsEnabled
#define glLinkProgram fletglLinkProgram
#define glShaderSource fletglShaderSource
#define glTexImage2D fletglTexImage2D
#define glTexParameterf fletglTexParameterf
#define glTexParameteri fletglTexParameteri
#define glUniform1f fletglUniform1f
#define glUniform1i fletglUniform1i
#define glUniform4f fletglUniform4f
#define glUniformMatrix4fv fletglUniformMatrix4fv
#define glUseProgram fletglUseProgram
#define glValidateProgram fletglValidateProgram
#define glVertexAttribPointer fletglVertexAttribPointer
#define glViewport fletglViewport
// clang-format on
