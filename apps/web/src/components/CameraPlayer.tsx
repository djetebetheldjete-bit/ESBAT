"use client";

import { useEffect, useRef, useState } from "react";

export interface Camera { key: string; label: string; position: string | null; protocol: "hls" | "mjpeg" | "whep" | "aucun"; url: string | null; notes: string | null }

type State = { kind: "idle" | "loading" | "playing" } | { kind: "error"; message: string };

/** Lecture d'un flux réel déclaré pour une caméra. Rien n'est affiché si aucun flux n'est déclaré ou s'il ne répond pas. */
export default function CameraPlayer({ cam, active }: { cam: Camera; active: boolean }) {
  const video = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<State>({ kind: "idle" });

  useEffect(() => {
    if (!active || !cam.url || cam.protocol === "aucun" || cam.protocol === "mjpeg") return;
    const v = video.current;
    if (!v) return;
    let cleanup = () => {};
    let cancelled = false;
    setState({ kind: "loading" });
    const fail = (message: string) => !cancelled && setState({ kind: "error", message });
    const ok = () => !cancelled && setState({ kind: "playing" });
    v.onplaying = ok;

    if (cam.protocol === "hls") {
      if (v.canPlayType("application/vnd.apple.mpegurl")) {
        v.src = cam.url;
        v.onerror = () => fail("le flux ne répond pas");
        v.play().catch(() => {});
        cleanup = () => { v.removeAttribute("src"); v.load(); };
      } else {
        import("hls.js").then(({ default: Hls }) => {
          if (cancelled) return;
          if (!Hls.isSupported()) return fail("lecture HLS non prise en charge par ce navigateur");
          const hls = new Hls({ lowLatencyMode: true });
          hls.on(Hls.Events.ERROR, (_e, d) => { if (d.fatal) fail(`flux indisponible (${d.details})`); });
          hls.loadSource(cam.url!);
          hls.attachMedia(v);
          v.play().catch(() => {});
          cleanup = () => hls.destroy();
        });
      }
    } else if (cam.protocol === "whep") {
      // WebRTC-HTTP Egress Protocol (RFC 9725) : offre SDP envoyée au serveur du navire, réponse SDP en retour
      const pc = new RTCPeerConnection();
      pc.addTransceiver("video", { direction: "recvonly" });
      pc.addTransceiver("audio", { direction: "recvonly" });
      pc.ontrack = (e) => { v.srcObject = e.streams[0]; v.play().catch(() => {}); };
      pc.onconnectionstatechange = () => { if (pc.connectionState === "failed") fail("connexion WebRTC impossible"); };
      (async () => {
        try {
          await pc.setLocalDescription(await pc.createOffer());
          const res = await fetch(cam.url!, { method: "POST", headers: { "Content-Type": "application/sdp" }, body: pc.localDescription!.sdp });
          if (!res.ok) return fail(`le serveur de flux répond ${res.status}`);
          await pc.setRemoteDescription({ type: "answer", sdp: await res.text() });
        } catch { fail("le serveur de flux ne répond pas"); }
      })();
      cleanup = () => { pc.close(); v.srcObject = null; };
    }
    return () => { cancelled = true; cleanup(); setState({ kind: "idle" }); };
  }, [active, cam.url, cam.protocol]);

  return (
    <figure className="overflow-hidden rounded-md border border-shelf bg-black">
      <div className="relative aspect-video">
        {cam.protocol === "mjpeg" && cam.url && active ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={cam.url} alt={`Flux en direct : ${cam.label}`} className="h-full w-full object-contain"
            onLoad={() => setState({ kind: "playing" })} onError={() => setState({ kind: "error", message: "le flux ne répond pas" })} />
        ) : (
          <video ref={video} muted playsInline controls={state.kind === "playing"} className="h-full w-full object-contain" aria-label={`Flux en direct : ${cam.label}`} />
        )}
        {state.kind !== "playing" && (
          <div className="absolute inset-0 grid place-items-center p-4 text-center text-sm text-kelp">
            {!cam.url || cam.protocol === "aucun" ? "Aucun flux déclaré pour cette caméra."
              : !active ? "Flux en pause."
              : state.kind === "error" ? `Pas d’image : ${state.message}.`
              : "Connexion au flux…"}
          </div>
        )}
        {state.kind === "playing" && <span className="absolute left-2 top-2 rounded bg-alert/90 px-1.5 py-0.5 text-[11px] font-medium text-white">En direct</span>}
      </div>
      <figcaption className="flex justify-between gap-2 border-t border-shelf bg-deep px-3 py-2 text-xs">
        <span>{cam.label}{cam.position ? <span className="text-kelp"> · {cam.position}</span> : null}</span>
        <span className="text-kelp">{cam.protocol === "aucun" ? "sans flux" : cam.protocol.toUpperCase()}</span>
      </figcaption>
    </figure>
  );
}
