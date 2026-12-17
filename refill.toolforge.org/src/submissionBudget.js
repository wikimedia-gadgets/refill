function preferencesOrDefault( pending, ms = 2000 ) {
	let timer;
	return Promise.race( [
		Promise.resolve( pending ).catch( () => null ),
		new Promise( ( resolve ) => {
			timer = setTimeout( () => resolve( null ), ms );
		} )
	] ).finally( () => clearTimeout( timer ) );
}

module.exports = { preferencesOrDefault };
