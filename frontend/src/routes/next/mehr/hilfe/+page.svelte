<script lang="ts">
	import Icon from '#lib/next/Icon.svelte';
	import Page from '#lib/next/Page.svelte';
	import { BASE } from '#lib/next/paths.js';
</script>

<Page title="Hilfe" back="{BASE}/mehr">
	<div class="c-group">
		<details>
			<summary class="c-row"><span>Werte und Farben</span><Icon name="next" size={20} /></summary>
			<p class="c-hint">
				Die große Zahl auf der Startseite ist dein letzter Messwert. Ihre Farbe zeigt, wo er liegt:
			</p>
			<ul class="legend">
				<li><i class="ok"></i>Grün: im Ziel</li>
				<li><i class="high"></i>Gelb: über dem Ziel</li>
				<li><i class="low"></i>Orange: unter dem Ziel</li>
				<li><i class="peak"></i>Rot: kritisch, sehr hoch oder sehr tief</li>
				<li><i class="still"></i>Grau: veraltet, seit längerem kein neuer Wert</li>
			</ul>
			<p class="c-hint">Deine Grenzen stellst du hier ein:</p>
			<a class="c-row" href="{BASE}/mehr/grenzwerte">
				<span>Grenzwerte</span><Icon name="next" size={20} />
			</a>
		</details>

		<details>
			<summary class="c-row"><span>Eintragen</span><Icon name="next" size={20} /></summary>
			<p class="c-hint">
				Mit dem runden Plus in der Mitte der unteren Leiste trägst du Mahlzeiten (KE), Insulin,
				Basal oder eine Notiz ein.
			</p>
			<p class="c-hint">
				Ohne Netz wird der Eintrag gemerkt und übertragen, sobald du wieder online bist.
			</p>
		</details>

		<details>
			<summary class="c-row"><span>Verlauf</span><Icon name="next" size={20} /></summary>
			<p class="c-hint">
				Im Verlauf siehst du die Kurve mit deinen Einträgen. Mit Tag oder Woche wählst du den
				Zeitraum, mit den Pfeilen blätterst du zurück und vor.
			</p>
			<p class="c-hint">
				Unter der Kurve kannst du nach Einträgen filtern. Ziehst du über die Kurve, wird der nächste
				Eintrag markiert.
			</p>
		</details>
	</div>
</Page>

<style>
	.legend {
		padding: 0 0 12px;
		list-style: none;
	}

	.legend li {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 4px 0;
		color: var(--ink);
		font-size: 15px;
		line-height: 1.4;
	}

	.legend i {
		flex: none;
		width: 12px;
		height: 12px;
		border-radius: 50%;
		background: var(--muted);
	}

	.legend .ok {
		background: var(--ok);
	}

	.legend .high {
		background: var(--high);
	}

	.legend .low {
		background: var(--low);
	}

	.legend .peak {
		background: var(--peak);
	}
</style>
