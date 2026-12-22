'use strict';

const { preferencesOrDefault } = require( '../../src/submissionBudget' );

test( 'unresponsive storage falls back without waiting forever', async () => {
	jest.useFakeTimers();
	try {
		const pending = preferencesOrDefault( new Promise( () => {} ), 10 );
		jest.advanceTimersByTime( 10 );
		await expect( pending ).resolves.toBeNull();
	} finally {
		jest.useRealTimers();
	}
} );

test( 'valid preferences are retained', async () => {
	await expect( preferencesOrDefault( Promise.resolve( { en: 'mdy' } ) ) ).resolves.toEqual( { en: 'mdy' } );
} );
