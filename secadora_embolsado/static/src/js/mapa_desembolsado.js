/** @odoo-module **/

import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const ETAPAS = ["inicio", "mitad", "final"];
const ETIQUETA_ETAPA = { inicio: "Inicio", mitad: "Mitad", final: "Final" };

// Gráfico de un parámetro a lo largo de la silobolsa
const G = { w: 320, h: 120, l: 36, r: 10, t: 10, b: 22 };

export class MapaDesembolsado extends Component {
    static template = "secadora_embolsado.MapaDesembolsado";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, loading: true, seleccionada: null });
        onWillStart(() => this.cargar());
    }

    async cargar() {
        this.state.loading = true;
        const data = await this.orm.call("secadora.silobolsa", "get_mapa_desembolsado", []);
        this.state.data = data;
        // Mantener la selección al refrescar; si no hay, la que está en curso
        const todas = this.todas(data);
        const actual = this.state.seleccionada && todas.find((s) => s.id === this.state.seleccionada.id);
        this.state.seleccionada = actual || todas.find((s) => s.en_desembolsado) || null;
        this.state.loading = false;
    }

    todas(data = this.state.data) {
        if (!data) {
            return [];
        }
        return [...data.bloques.flatMap((b) => b.silobolsas), ...data.sin_ubicar];
    }

    // ------------------------------------------------------------------
    // Formato
    // ------------------------------------------------------------------

    kg(valor) {
        return Math.round(valor || 0).toLocaleString("es-CO");
    }

    ton(valor) {
        return ((valor || 0) / 1000).toLocaleString("es-CO", { maximumFractionDigits: 1 });
    }

    num(valor) {
        if (valor === null || valor === undefined) {
            return "—";
        }
        return valor.toLocaleString("es-CO", { minimumFractionDigits: 1, maximumFractionDigits: 2 });
    }

    dif(valor) {
        if (valor === null || valor === undefined) {
            return "";
        }
        const signo = valor > 0 ? "+" : "";
        return signo + valor.toLocaleString("es-CO", { maximumFractionDigits: 2 });
    }

    etapa(etapa) {
        return ETIQUETA_ETAPA[etapa] || "";
    }

    // ------------------------------------------------------------------
    // Mapa
    // ------------------------------------------------------------------

    altoBarra(sb) {
        const max = this.state.data.max_embolsado_kg || 1;
        return Math.round(50 + 170 * (sb.embolsado_kg / max));
    }

    claseBarra(sb) {
        const clases = ["o_mapa_sb"];
        clases.push(sb.custodia === "titulos" ? "o_mapa_titulos" : sb.custodia === "excedente" ? "o_mapa_excedente" : "o_mapa_sin_custodia");
        if (sb.estado === "vaciado") {
            clases.push("o_mapa_vacia");
        } else if (sb.en_desembolsado) {
            clases.push("o_mapa_en_curso");
        }
        if (sb.siguiente) {
            clases.push("o_mapa_siguiente");
        }
        if (this.state.seleccionada && this.state.seleccionada.id === sb.id) {
            clases.push("o_mapa_seleccionada");
        }
        return clases.join(" ");
    }

    estiloRelleno(sb) {
        const alto = Math.max(0, Math.min(1, sb.restante_frac)) * 100;
        // Inicio abajo, final arriba: desde el final se vacía de arriba hacia abajo
        const ancla = sb.sentido === "desde_inicio" ? "top" : "bottom";
        return `${ancla}: 0; height: ${alto}%;`;
    }

    puntos(sb) {
        // Un punto por camión con muestra, donde salió de la bolsa
        return sb.salidas
            .filter((s) => s.muestras.length)
            .map((s) => ({
                key: s.linea_id,
                estilo: `bottom: calc(${(s.posicion * 100).toFixed(1)}% - 4px);`,
                clase: "o_mapa_punto o_mapa_" + (s.comparable ? s.semaforo || "sin_dato" : "no_comparable"),
                titulo: `${s.pesaje} · ${this.kg(s.kg)} kg · ${this.etapa(s.etapa)}`,
            }));
    }

    tituloBarra(sb) {
        return `${sb.name}: embolsado ${this.kg(sb.embolsado_kg)} kg · salió ${this.kg(sb.desembolsado_kg)} kg · saldo ${this.kg(sb.saldo_kg)} kg`;
    }

    seleccionar(sb) {
        this.state.seleccionada = sb;
    }

    get pctCoinciden() {
        const t = this.state.data.totales;
        return t.muestras ? Math.round((t.coinciden / t.muestras) * 100) : null;
    }

    // ------------------------------------------------------------------
    // Detalle de la silobolsa
    // ------------------------------------------------------------------

    get frente() {
        // Posición (0 = inicio, 1 = final) por donde va el desembolsado
        const sb = this.state.seleccionada;
        if (!sb || !sb.embolsado_kg) {
            return null;
        }
        const frac = Math.min(1, sb.desembolsado_kg / sb.embolsado_kg);
        return sb.sentido === "desde_inicio" ? frac : 1 - frac;
    }

    grafico(param) {
        const sb = this.state.seleccionada;
        const campo = param.campo;
        const x = (pos) => G.l + pos * (G.w - G.l - G.r);
        const escalones = ETAPAS.map((etapa, i) => ({
            etapa,
            valor: sb.perfil[etapa] && sb.perfil[etapa][campo],
            x1: x(i / 3),
            x2: x((i + 1) / 3),
        })).filter((e) => e.valor !== null && e.valor !== undefined);

        const muestras = [];
        for (const salida of sb.salidas) {
            for (const m of salida.muestras) {
                const p = m.parametros[campo];
                if (p && p.mula !== null && p.mula !== undefined) {
                    muestras.push({
                        key: `${salida.linea_id}-${m.id}`,
                        valor: p.mula,
                        pos: salida.posicion,
                        hueco: !salida.comparable || salida.mezcla,
                        semaforo: salida.comparable ? p.semaforo || "sin_dato" : "no_comparable",
                        titulo: `${salida.pesaje} (${m.name}): mula ${this.num(p.mula)} · embolsado ${this.num(p.esperado)}`,
                    });
                }
            }
        }

        const valores = [...escalones.map((e) => e.valor), ...muestras.map((m) => m.valor)];
        if (!valores.length) {
            return null;
        }
        let min = Math.min(...valores);
        let max = Math.max(...valores);
        const margen = Math.max(param.tolerancia, (max - min) * 0.15);
        min -= margen;
        max += margen;
        const y = (v) => G.t + (1 - (v - min) / (max - min)) * (G.h - G.t - G.b);

        return {
            w: G.w,
            h: G.h,
            ejeY: G.h - G.b,
            xIni: G.l,
            xFin: G.w - G.r,
            escalones: escalones.map((e) => ({
                ...e,
                y: y(e.valor),
                yAlto: y(e.valor + param.tolerancia),
                yBajo: y(e.valor - param.tolerancia),
                etiqueta: this.num(e.valor),
            })),
            muestras: muestras.map((m) => ({ ...m, cx: x(m.pos), cy: y(m.valor) })),
            ticks: [
                { y: y(max - margen), label: this.num(max - margen) },
                { y: y(min + margen), label: this.num(min + margen) },
            ],
            divisiones: [x(1 / 3), x(2 / 3)],
            etiquetasX: ETAPAS.map((etapa, i) => ({ x: x((i + 0.5) / 3), label: ETIQUETA_ETAPA[etapa] })),
            frente: this.frente === null ? null : x(this.frente),
        };
    }

    claseValor(p) {
        if (!p || !p.semaforo) {
            return "";
        }
        return "o_mapa_txt_" + p.semaforo;
    }

    abrir(model, id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: id,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("secadora_mapa_desembolsado", MapaDesembolsado);
