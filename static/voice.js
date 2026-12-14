/**
 * CobraVoz bidirectional audio client connected directly to Gemini Live via ephemeral token.
 */
window.CobraVoiceClient = (() => {
  const LIVE_WS_ENDPOINT =
    "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained";

  let ws = null;
  let audioCtx = null;
  let mediaStream = null;
  let workletNode = null;
  let analyser = null;
  let playbackGain = null;
  let meterRaf = null;
  let onAudioLevelCb = null;
  let nextPlayTime = 0;
  let active = false;
  let paused = false;
  let setupDone = false;
  let awaitingGreeting = false;
  let greetingTimer = null;
  let unmuteTimer = null;
  let prefetchedToken = null;
  let prefetchedAt = 0;
  let prefetchPromise = null;
  const TOKEN_TTL_MS = 20 * 60 * 1000;

  async function fetchFreshToken() {
    const tokenResp = await fetch("/api/voice/token", { method: "POST" });
    const parsed = await tokenResp.json().catch(() => ({}));
    if (!tokenResp.ok || !parsed.token) {
      const msg = extractErrorMessage(parsed, "No se pudo obtener el token de voz en vivo.");
      throw new Error(msg);
    }
    return parsed;
  }

  function prefetchToken() {
    if (prefetchedToken && Date.now() - prefetchedAt < TOKEN_TTL_MS) {
      return Promise.resolve(prefetchedToken);
    }
    if (prefetchPromise) return prefetchPromise;
    prefetchPromise = fetchFreshToken()
      .then((data) => {
        prefetchedToken = data;
        prefetchedAt = Date.now();
        return data;
      })
      .catch(() => null)
      .finally(() => {
        prefetchPromise = null;
      });
    return prefetchPromise;
  }

  async function consumeOrFetchToken() {
    if (prefetchedToken && Date.now() - prefetchedAt < TOKEN_TTL_MS) {
      const cached = prefetchedToken;
      prefetchedToken = null;
      prefetchedAt = 0;
      return cached;
    }
    if (prefetchPromise) {
      const awaited = await prefetchPromise;
      if (awaited && awaited.token) {
        prefetchedToken = null;
        prefetchedAt = 0;
        return awaited;
      }
    }
    return await fetchFreshToken();
  }

  function arrayBufferToBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    const chunkSize = 8192;
    let binary = "";
    for (let i = 0; i < bytes.length; i += chunkSize) {
      const slice = bytes.subarray(i, i + chunkSize);
      binary += String.fromCharCode.apply(null, slice);
    }
    return btoa(binary);
  }

  function base64ToUint8Array(b64) {
    const binary = atob(b64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  }

  function playPcm24k(arrayBuffer) {
    if (!audioCtx || !playbackGain) return;
    const int16 = new Int16Array(arrayBuffer);
    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 0x8000;
    }
    const buffer = audioCtx.createBuffer(1, float32.length, 24000);
    buffer.copyToChannel(float32, 0);
    const src = audioCtx.createBufferSource();
    src.buffer = buffer;
    src.connect(playbackGain);
    const now = audioCtx.currentTime;
    if (nextPlayTime < now) nextPlayTime = now;
    src.start(nextPlayTime);
    nextPlayTime += buffer.duration;
  }

  function formatMicError(err) {
    const name = err && err.name ? err.name : "";
    if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") {
      return (
        "El navegador bloqueó el micrófono. Si la estás abriendo dentro del visor integrado del editor, " +
        "ábrela directamente en Chrome o Edge y habilita Micrófono → Permitir en el candado junto a la URL."
      );
    }
    if (name === "NotFoundError" || name === "DevicesNotFoundError") {
      return "No se detectó ningún micrófono conectado en este equipo.";
    }
    return "No se pudo abrir el micrófono: " + (err && err.message ? err.message : err);
  }

  async function requestMicStream() {
    try {
      return await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
    } catch (err) {
      if (err && (err.name === "OverconstrainedError" || err.name === "ConstraintNotSatisfiedError")) {
        return await navigator.mediaDevices.getUserMedia({ audio: true });
      }
      throw err;
    }
  }

  function startMeter() {
    if (!analyser || !onAudioLevelCb) return;
    const bins = new Uint8Array(analyser.frequencyBinCount);
    const tick = () => {
      if (!active) return;
      if (paused) {
        onAudioLevelCb(0);
      } else {
        analyser.getByteFrequencyData(bins);
        let sum = 0;
        for (let i = 0; i < bins.length; i++) sum += bins[i];
        const norm = Math.min(1, sum / (bins.length * 110));
        onAudioLevelCb(norm);
      }
      meterRaf = requestAnimationFrame(tick);
    };
    meterRaf = requestAnimationFrame(tick);
  }

  function setPaused(nextPaused) {
    paused = Boolean(nextPaused);
    if (mediaStream) {
      mediaStream.getAudioTracks().forEach((track) => {
        track.enabled = !paused;
      });
    }
    if (paused && onAudioLevelCb) {
      onAudioLevelCb(0);
    }
    return paused;
  }

  function isPaused() {
    return paused;
  }

  function extractErrorMessage(data, fallback) {
    const detail = data && data.detail;
    if (detail && typeof detail === "object") {
      return detail.message || detail.error_type || fallback;
    }
    if (typeof detail === "string" && detail) {
      return detail;
    }
    return fallback;
  }

  async function executeToolCall(fnCall, handlers) {
    const fnName = fnCall && fnCall.name ? fnCall.name : "";
    const args = (fnCall && fnCall.args) || {};

    try {
      if (fnName === "crear_cobro") {
        const resp = await fetch("/api/cobros", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            amount: Number(args.amount),
            concept: args.concept || "Servicio de estética",
            cliente: args.cliente || "Clienta",
            categoria: args.categoria || null,
            tipo: args.tipo || "servicio",
            cita_fecha: args.cita_fecha || null,
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          const errMsg = extractErrorMessage(data, "No se pudo generar el cobro.");
          if (handlers.onError) handlers.onError(errMsg);
          return { ok: false, error: errMsg };
        }
        window.dispatchEvent(
          new CustomEvent("cobravoz:tool_result", {
            detail: { type: "cobro_created", payload: data },
          })
        );
        return {
          ok: true,
          mensaje: "Listo, el QR ya está en pantalla",
          amount: data.amount,
          concept: data.concept,
          categoria: data.categoria,
        };
      }

      if (fnName === "agendar_cita") {
        const resp = await fetch("/api/citas", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            cliente: args.cliente || "Clienta",
            servicio: args.servicio || "Servicio de estética",
            categoria: args.categoria || null,
            fecha_hora: args.fecha_hora || "Por confirmar",
            adelanto_monto: args.adelanto_monto ? Number(args.adelanto_monto) : null,
            notas: args.notas || null,
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          const errMsg = extractErrorMessage(data, "No se pudo agendar la cita.");
          if (handlers.onError) handlers.onError(errMsg);
          return { ok: false, error: errMsg };
        }
        if (data.cobro) {
          window.dispatchEvent(
            new CustomEvent("cobravoz:tool_result", {
              detail: { type: "cobro_created", payload: data.cobro },
            })
          );
        } else if (data.cita) {
          window.dispatchEvent(
            new CustomEvent("cobravoz:tool_result", {
              detail: { type: "cita_created", payload: data.cita },
            })
          );
        }
        return {
          ok: true,
          cliente: data.cita ? data.cita.cliente : null,
          servicio: data.cita ? data.cita.servicio : null,
          fecha_hora: data.cita ? data.cita.fecha_hora : null,
          estado: data.cita ? data.cita.estado : null,
          qr_en_pantalla: Boolean(data.cobro),
        };
      }

      if (fnName === "consultar_resumen") {
        const resp = await fetch("/api/resumen-dia");
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          return { ok: false, error: extractErrorMessage(data, "No se pudo consultar el resumen.") };
        }
        return data;
      }

      if (fnName === "consultar_citas") {
        const resp = await fetch("/api/citas");
        const list = await resp.json().catch(() => []);
        if (!resp.ok || !Array.isArray(list)) {
          return { ok: false, error: "No se pudieron consultar las citas." };
        }
        const visible = list.filter((c) => c && c.estado !== "cancelada");
        return { total: visible.length, citas: visible.slice(0, 10) };
      }

      if (fnName === "reagendar_cita") {
        const norm = (s) =>
          String(s || "")
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .trim()
            .replace(/\s+/g, " ");
        const targetClient = norm(args.cliente);
        const listResp = await fetch("/api/citas");
        const list = await listResp.json().catch(() => []);
        if (!listResp.ok || !Array.isArray(list)) {
          return { ok: false, error: "No se pudieron consultar las citas para reagendar." };
        }
        const activeStates = new Set(["agendada", "pendiente_adelanto", "confirmada"]);
        const match = list.find(
          (c) =>
            c &&
            activeStates.has(c.estado) &&
            (norm(c.cliente) === targetClient ||
              norm(c.cliente).includes(targetClient) ||
              targetClient.includes(norm(c.cliente)))
        );
        if (!match) {
          return {
            ok: false,
            error: `No encontré ninguna cita activa para ${args.cliente || "esa clienta"}.`,
          };
        }
        const updResp = await fetch(`/api/citas/${encodeURIComponent(match.id)}/fecha`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ fecha_hora: args.nueva_fecha_hora || "" }),
        });
        const updData = await updResp.json().catch(() => ({}));
        if (!updResp.ok) {
          const errMsg = extractErrorMessage(updData, "No se pudo cambiar el horario de la cita.");
          if (handlers.onError) handlers.onError(errMsg);
          return { ok: false, error: errMsg };
        }
        window.dispatchEvent(
          new CustomEvent("cobravoz:tool_result", {
            detail: { type: "cita_updated", payload: updData },
          })
        );
        return {
          ok: true,
          cliente: updData.cliente,
          servicio: updData.servicio,
          fecha_hora: updData.fecha_hora,
        };
      }

      return { ok: false, error: `Herramienta desconocida: ${fnName}` };
    } catch (err) {
      return { ok: false, error: String(err && err.message ? err.message : err) };
    }
  }

  function announce(text) {
    if (!active || !setupDone || !ws || ws.readyState !== WebSocket.OPEN || !text) {
      return false;
    }
    ws.send(
      JSON.stringify({
        clientContent: {
          turns: [
            {
              role: "user",
              parts: [{ text: `[NOTIFICACION DEL SISTEMA]: ${text}` }],
            },
          ],
          turnComplete: true,
        },
      })
    );
    return true;
  }

  async function decodeMessageText(data) {
    if (typeof data === "string") return data;
    if (data instanceof ArrayBuffer) return new TextDecoder().decode(data);
    if (data instanceof Blob) return await data.text();
    return "";
  }

  async function start(handlers) {
    if (active) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      handlers.onError("Tu navegador no soporta captura de micrófono. Usa la barra de texto.");
      return;
    }

    onAudioLevelCb = handlers.onAudioLevel || null;

    const audioInitPromise = (async () => {
      mediaStream = await requestMicStream();
      audioCtx = new AudioContext({ sampleRate: 16000 });
      if (audioCtx.state === "suspended") {
        await audioCtx.resume();
      }
      await audioCtx.audioWorklet.addModule("/static/audio-processor.js?v=27");

      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 64;
      analyser.smoothingTimeConstant = 0.72;

      playbackGain = audioCtx.createGain();
      playbackGain.gain.value = 1.0;
      playbackGain.connect(analyser);
      playbackGain.connect(audioCtx.destination);
    })();

    const tokenPromise = consumeOrFetchToken();

    let tokenData;
    try {
      const [, resolvedToken] = await Promise.all([audioInitPromise, tokenPromise]);
      tokenData = resolvedToken;
    } catch (err) {
      await stop();
      const isMicErr = err && err.name && /NotAllowed|Permission|NotFound|Devices|Overconstrained|Constraint|Security/i.test(err.name);
      handlers.onError(
        isMicErr
          ? formatMicError(err)
          : (err && err.message ? err.message : "Error de red al iniciar voz en vivo.")
      );
      if (handlers.onStopped) handlers.onStopped();
      return;
    }

    const wsEndpoint = `${LIVE_WS_ENDPOINT}?access_token=${encodeURIComponent(tokenData.token)}`;
    ws = new WebSocket(wsEndpoint);
    ws.binaryType = "arraybuffer";
    active = true;
    paused = false;
    setupDone = false;
    awaitingGreeting = true;

    ws.onopen = () => {
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      ws.send(
        JSON.stringify({
          setup: {
            model: tokenData.model,
            generationConfig: { responseModalities: ["AUDIO"] },
            systemInstruction: { parts: [{ text: tokenData.system_instruction }] },
            tools: tokenData.tools,
            inputAudioTranscription: {},
            outputAudioTranscription: {},
          },
        })
      );
    };

    ws.onmessage = async (event) => {
      try {
        const raw = await decodeMessageText(event.data);
        if (!raw) return;
        const msg = JSON.parse(raw);

        if (msg.setupComplete && !setupDone) {
          setupDone = true;
          if (audioCtx && mediaStream) {
            const source = audioCtx.createMediaStreamSource(mediaStream);
            if (analyser) {
              source.connect(analyser);
            }
            workletNode = new AudioWorkletNode(audioCtx, "pcm-capture-processor");
            workletNode.port.onmessage = (e) => {
              if (!paused && !awaitingGreeting && ws && ws.readyState === WebSocket.OPEN) {
                ws.send(
                  JSON.stringify({
                    realtimeInput: {
                      audio: {
                        data: arrayBufferToBase64(e.data),
                        mimeType: "audio/pcm;rate=16000",
                      },
                    },
                  })
                );
              }
            };
            source.connect(workletNode);
          }

          startMeter();
          handlers.onReady({ model: tokenData.model });

          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(
              JSON.stringify({
                clientContent: {
                  turns: [
                    {
                      role: "user",
                      parts: [
                        {
                          text:
                            "[INICIO DE SESION]: Saluda a Pinker con voz amable y natural " +
                            "(en 1 oración corta) y pregúntale qué cobro o cita preparamos hoy.",
                        },
                      ],
                    },
                  ],
                  turnComplete: true,
                },
              })
            );
          }
          return;
        }

        const content = msg.serverContent;
        if (content) {
          if (content.inputTranscription && content.inputTranscription.text) {
            handlers.onTranscriptUser(content.inputTranscription.text);
          }
          if (content.outputTranscription && content.outputTranscription.text) {
            handlers.onTranscriptAi(content.outputTranscription.text);
          }
          if (content.interrupted) {
            nextPlayTime = audioCtx ? audioCtx.currentTime : 0;
          }
          const parts = content.modelTurn && Array.isArray(content.modelTurn.parts) ? content.modelTurn.parts : [];
          for (let i = 0; i < parts.length; i++) {
            const inline = parts[i] && parts[i].inlineData;
            if (inline && inline.data) {
              const bytes = base64ToUint8Array(inline.data);
              playPcm24k(bytes.buffer);
            }
          }
          if (content.turnComplete) {
            if (awaitingGreeting) {
              const remainingMs = audioCtx
                ? Math.max(0, (nextPlayTime - audioCtx.currentTime) * 1000) + 250
                : 250;
              if (unmuteTimer) clearTimeout(unmuteTimer);
              unmuteTimer = setTimeout(() => {
                unmuteTimer = null;
                awaitingGreeting = false;
              }, remainingMs);
            }
            if (handlers.onTurnComplete) {
              handlers.onTurnComplete();
            }
          }
        }

        const toolCall = msg.toolCall;
        if (toolCall && Array.isArray(toolCall.functionCalls) && toolCall.functionCalls.length > 0) {
          const functionResponses = [];
          for (let i = 0; i < toolCall.functionCalls.length; i++) {
            const fnCall = toolCall.functionCalls[i];
            const result = await executeToolCall(fnCall, handlers);
            functionResponses.push({
              id: fnCall.id,
              name: fnCall.name,
              response: result,
            });
          }
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ toolResponse: { functionResponses } }));
          }
        }
      } catch (_) {}
    };

    ws.onclose = () => {
      if (active) {
        const failedBeforeSetup = !setupDone;
        if (failedBeforeSetup && handlers.onError) {
          handlers.onError("No se pudo conectar con la voz en vivo. Verifica tu conexión o usa la barra de texto.");
        }
        stop().then(() => {
          if (handlers.onStopped) handlers.onStopped();
        });
      }
    };
  }

  async function stop() {
    active = false;
    paused = false;
    setupDone = false;
    awaitingGreeting = false;
    if (greetingTimer) {
      clearTimeout(greetingTimer);
      greetingTimer = null;
    }
    if (unmuteTimer) {
      clearTimeout(unmuteTimer);
      unmuteTimer = null;
    }
    nextPlayTime = 0;
    if (meterRaf) {
      cancelAnimationFrame(meterRaf);
      meterRaf = null;
    }
    if (onAudioLevelCb) {
      onAudioLevelCb(0);
      onAudioLevelCb = null;
    }
    if (workletNode) {
      workletNode.disconnect();
      workletNode = null;
    }
    if (playbackGain) {
      playbackGain.disconnect();
      playbackGain = null;
    }
    analyser = null;
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    if (audioCtx) {
      await audioCtx.close().catch(() => {});
      audioCtx = null;
    }
    if (ws) {
      try {
        ws.close();
      } catch (_) {}
      ws = null;
    }
    setTimeout(() => {
      if (!active) prefetchToken();
    }, 1500);
  }

  function isActive() {
    return active;
  }

  return { start, stop, isActive, setPaused, isPaused, announce, prefetchToken };
})();
