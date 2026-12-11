import { Link } from "react-router-dom";
import { Async, Card, PageHead, label, useApi } from "../ui.jsx";

const STEPS = [
  ["1", "Learn healthy behaviour", "For each signal, a model learns from 2006-2011 what a healthy turbine shows in given conditions (wind, power history, ambient and nacelle temperature)."],
  ["2", "Compare every 10 minutes", "The measured value is compared with that expectation. The difference is expressed in standard deviations of normal model error and smoothed over hours, so single spikes do not raise alerts."],
  ["3", "Raise evidence, not verdicts", "A deviation that stays beyond the signal's threshold for at least 3 hours becomes an alert. An engineer reviews it, records an investigation and decides the outcome."],
];

export function Help() {
  const m = useApi("/models/metrics");
  return (
    <>
      <PageHead title="How AASEF works" sub="What the numbers mean, how alerts are raised and what they cannot tell you." />
      <div className="stack">
        <div className="grid g3 steps">
          {STEPS.map(([n, t, d]) => (
            <Card key={n}><div className="stepnum" aria-hidden="true">{n}</div><h2>{t}</h2><p className="muted" style={{ margin: 0 }}>{d}</p></Card>))}
        </div>

        <Card title="Reading an alert">
          <dl className="kv">
            <dt>Measured vs expected</dt><dd>The value the sensor reported at the peak of the alert, next to the value a healthy turbine would show in the same conditions.</dd>
            <dt>Deviation (sd)</dt><dd>How far the difference is from normal model error, in standard deviations. Around 0 is normal; the alert threshold for each signal is listed below.</dd>
            <dt>Severity</dt><dd><b>High</b>: peak at least twice the threshold, or lasting 72 hours or more. <b>Medium</b>: at least 1.4 times the threshold, or 24 hours or more. <b>Low</b>: everything else.</dd>
            <dt>What the model depends on</dt><dd>The inputs that shape the expectation most. They explain how the expectation is formed, not what caused the deviation.</dd>
            <dt>Status</dt><dd><b>Open</b> (new), <b>investigating</b> (an investigation is linked), <b>acknowledged</b> (reviewed and real), <b>dismissed</b> (reviewed, false positive).</dd>
          </dl>
        </Card>

        <Card title="Alert thresholds per signal">
          <p className="muted small">Each threshold is the lowest value that gave no more than 12 alerts in the two validation years (about 0.5 false alerts per month), so the alert rate stays manageable for a maintenance team.</p>
          <Async state={m}>{(d) => (
            <div className="tablewrap"><table className="cards"><thead><tr><th>Signal</th><th>Threshold</th><th>Typical model error (test years)</th><th>False alerts per month (test years)</th></tr></thead>
              <tbody>{Object.entries(d.thresholds).map(([c, t]) => (
                <tr key={c}><td data-label="Signal">{label(c)}</td><td data-label="Threshold">{t} sd</td>
                  <td data-label="Model error">{d.nbm[c]?.test_MAE} {d.nbm[c]?.unit}</td><td data-label="False alerts">{d.false_alerts_per_month_test.nbm[c]}</td></tr>))}</tbody></table></div>)}</Async>
        </Card>

        <div className="grid g2">
          <Card title="What to do with an alert">
            <ol className="tight">
              <li>Open the alert and look at the chart: is it a gradual drift, a sudden step or a short burst?</li>
              <li>Check the operating context at the peak and whether other signals deviated at the same time.</li>
              <li>Ask the maintenance assistant what the approved documents say about that component.</li>
              <li>Start an investigation, record checks and readings as notes, and close it with an outcome.</li>
              <li>Download the PDF report for the maintenance record.</li>
            </ol>
            <p className="small muted" style={{ marginTop: 10 }}>Closing an investigation as a false positive dismisses the alert; any other outcome marks it acknowledged.</p>
          </Card>
          <Card title="Limits you should know">
            <ul className="tight">
              <li>Alerts are statistical deviations. Sensor changes, maintenance work and control changes also cause them.</li>
              <li>No labelled failures exist for this turbine. Detection rates come from fault-injection testing (<Link to="/models">Model performance</Link>), not from field records.</li>
              <li>The models learned the turbine as it was in 2006-2011. A gearbox changeout is documented from October 2018 to July 2019; behaviour after a major replacement differs and the models should be retrained.</li>
              <li>Only operating periods are scored (wind above 4 m/s and power produced).</li>
              <li>The assistant answers only from approved documents, never authorises maintenance, and quotes its sources.</li>
            </ul>
          </Card>
        </div>

        <Card title="Data source">
          <p style={{ margin: 0 }}>Vestas V52 (850 kW) at Dundalk Institute of Technology, Ireland, 10-minute SCADA data from 30 January 2006 to 12 March 2020.
            R. Byrne and P. MacArtain, Mendeley Data, <a href="https://doi.org/10.17632/tm988rs48k.2" target="_blank" rel="noreferrer">doi:10.17632/tm988rs48k.2</a>, licensed CC BY 4.0.</p>
        </Card>
      </div>
    </>
  );
}
