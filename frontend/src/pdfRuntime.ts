import * as pdfjsLib from "pdfjs-dist";
import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

const pdfjsGlobal = globalThis as typeof globalThis & { pdfjsLib?: typeof pdfjsLib };
pdfjsGlobal.pdfjsLib = pdfjsLib;
pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

export const pdfViewerModulePromise = import("pdfjs-dist/web/pdf_viewer.mjs");

export const { getDocument, TextLayer } = pdfjsLib;
