import Axios from 'axios';
import Store from './Store';
import { preferencesOrDefault } from './submissionBudget';

export default {
	submissionError( error, fallback ) {
		const response = error && error.response;
		const message = response && response.data && response.data.message;
		return typeof message === 'string' && message.trim() ? message : fallback;
	},
	async submitTask( name, payload ) {
		const preferences = await preferencesOrDefault( Promise.resolve().then( () => Store.getItem( 'userpref' ) ) );
		if ( preferences ) {
			payload.preferences = preferences;
		}
		return Axios.post( `${ staticConfig.api }/${ name }`, payload, { timeout: 30000 } );
	}
};
