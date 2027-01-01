import * as ec from "echarts/core"
import { LineChart, BarChart, ScatterChart, CustomChart } from "echarts/charts"
import {
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  DataZoomComponent,
  MarkPointComponent,
} from "echarts/components"
import { SVGRenderer } from "echarts/renderers"
ec.use([
  SVGRenderer,
  LineChart,
  BarChart,
  ScatterChart,
  CustomChart,
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  DataZoomComponent,
  MarkPointComponent,
])
export { ec }
